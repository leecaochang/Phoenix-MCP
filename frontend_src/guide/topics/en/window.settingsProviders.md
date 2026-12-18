---
{ "id": "window.settingsProviders", "title": "{{label:workspace.aiProviders}}", "parent": "workspace.settings", "order": 1, "keywords": ["API key", "model", "LLM", "account", "credit", "TypeSafe", "JEV", "Clef", "Gemini Decision"], "sectionKeywords": { "provider-add": ["new account", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "offline", "local model", "price", "pricing", "billing", "free tier", "tokens per minute"], "decision-threshold": ["threshold", "confidence", "probability", "0.90"], "decision-provider": ["TypeSafe", "JEV", "fast path", "OpenCode", "Cloudflare"], "tool-loading": ["load_tools", "deferred tools", "tool search", "tokens", "too many tools", "context"] }, "covers": ["frontend_src/components/LlmProviderSettings.tsx", "frontend_src/components/ProviderAddForm.tsx", "frontend_src/components/DecisionProviderSettings.tsx", "custom_components/phoenix_mcp/tool_loading.py", "custom_components/phoenix_mcp/model_selection.py", "custom_components/phoenix_mcp/routing/decision_budget.py"] }
---
Add the AI provider accounts Phoenix uses. Each account needs an API key or, for a local model, a server address.

{{label:shell.agentChat}}, the {{label:settings.voiceCard}}, and {{label:settings.aiTaskCard}} each use one of these accounts, with a model you choose. They send the conversation and tool results to that provider. {{label:settings.aiImageCard}} also uses an account, with its image model. It sends the provider only the task's instructions and any source pictures.

The {{label:settings.healthLabel}} uses an account too, and sends its findings to that provider for review.

Related: [What leaves your home](guide:topic.security#leaves-home)

## Accounts {#provider-accounts}

Lists every account with its provider and default model. Select an account to show its options, and select it again to hide them.

If something is wrong with an account, such as a model the provider no longer offers, a warning appears in its options.

### {{label:settings.accountChangeModel}} {#change-model}

Select one of the models the provider offers. Models that can't use tools are grayed out, because Phoenix needs tools to act.

**{{label:settings.agentcliModelAuto}}** uses a current model suited to agent work. Phoenix keeps a model you pick yourself until the provider retires it, then switches to a replacement. If there's none, Phoenix keeps the retired model and warns you to select another.

When **{{label:settings.agentcliVerifyOptions}}** is on, saving also checks which options the model supports. This might use a little API credit.

Related: [How Phoenix picks a model](guide:topic.modelChoice)

### {{label:settings.accountRefreshModels}} {#refresh-models}

Reloads the provider's list of models. This uses no tokens. On a local Ollama server, Phoenix also asks about each model separately.

### {{label:settings.accountCheckOptions}} {#check-options}

Finds out which thinking levels the model supports and whether it can read images, by sending it a few very short requests.

This might use a little API credit, so Phoenix asks first. Hover over the button to see when it last ran.

Microsoft Azure, Amazon Bedrock, Infron, NVIDIA NIM, OpenCode, and Tencent Cloud TokenHub show no thinking levels for a model until it's checked. When you select such a model in the {{label:shell.agentChat}} dropdown, {{label:shell.agentChat}} checks it once without asking.

### Removing an account {#remove-account}

Deletes the account and its stored key after you confirm.

If the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, or {{label:settings.aiImageCard}} used the account, they lose it. Phoenix also removes the voice assistant and the entities it created for them. Home Assistant keeps the voice assistant if it's the only one.

Related: [{{label:settings.voiceCard}}](guide:window.settingsHome#voice-agent), [{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task), [{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)

### {{label:settings.toolLoadingLabel}} {#tool-loading}

Sets whether {{label:shell.agentChat}}, the {{label:settings.voiceCard}}, and {{label:settings.aiTaskCard}} send the access key's tools to this account's model all at once or in parts.

**{{label:settings.toolLoadingAuto}}** (default) loads tools in parts when the access key has many or large tools, or more tools than the provider accepts. Otherwise, Phoenix sends every tool at once.

**{{label:settings.toolLoadingAlways}}** loads in parts however few tools the key has. **{{label:settings.toolLoadingNever}}** sends every tool each time, unless the key has more tools than [the provider accepts](guide:topic.aiProviders#tool-limits).

The {{label:settings.toolLoadingLabel}} setting doesn't affect {{label:personas.home_companion.label}} keys.

Related: [Loading tools in parts](guide:topic.toolLoading)

## Adding an account {#provider-add}

1. Select **{{label:settings.addAccount}}** on the toolbar to show the providers.
2. Select a provider and fill in its fields. Select **{{label:settings.showSecret}}** to check the API key you pasted.
3. Select **{{label:settings.agentcliValidate}}**. This checks the details with the provider, but saves nothing yet.
4. Select a model, or keep **{{label:settings.agentcliModelAuto}}**. Then select **{{label:settings.agentcliDone}}**.

If you change a field after validating, validate again. Phoenix checks the details once more before it saves the account.

Most providers need only an API key, and some also ask for a region, a plan, an address, or an account ID. Some plans and free tiers don't work with Phoenix.

Related: [AI Provider Requirements](guide:topic.aiProviders)

## {{label:settings.catalogChecks}} {#catalog-checks}

Phoenix reloads the model list of each AI provider account on a schedule. This keeps the lists up to date, so **{{label:settings.agentcliModelAuto}}** can move to a newer model.

### {{label:settings.providerChecksLabel}} {#provider-checks}

Reloads any model list older than the period set in **{{label:settings.providerChecksHoursLabel}}**. This uses no tokens. On by default.

When it's off, Phoenix still reads a list for a new account, when a provider reports a missing model, and when you switch to **{{label:settings.agentcliModelAuto}}**.

### {{label:settings.providerChecksHoursLabel}} {#provider-checks-hours}

How old a model list gets before Phoenix reloads it: 6 to 720 hours (default 24). A shorter period picks up new models sooner.

## {{label:routing.providerSection}} {#decision-provider}

A decision provider is a small, fast model that carries out simple commands, so your main AI model doesn't have to. It saves the cost and the wait of a full model turn.

It works with **{{label:routing.enableChat}}** and **{{label:routing.enableVoice}}**. Phoenix tries Home Assistant's own sentence matching first. The decision provider handles the commands that sentence matching misses.

Decision providers come from Cloudflare, Google, Liquid, Microsoft, NVIDIA, OpenAI, OpenCode, OpenRouter, Perplexity, and TypeSafe, or run on your own server. [Decision providers](guide:topic.decisionProviders) lists each one and what it needs.

Add an account for each provider you want to use, or for each model if you run a local server. Phoenix uses one decision provider at a time.

A decision account is separate from any AI provider account from the same company. If you already use that key for an AI provider account, add it here again.

To use a decision provider, select its account in the list at the top of **{{label:routing.providerSection}}**. Phoenix also selects a new account as soon as you add it. To rely on sentence matching alone, select **{{label:routing.noProvider}}**.

A table lists each account with its model. Select an account's row to change its model, set its threshold, or remove it. Select the row again to hide these options.

Removing the account in use leaves Phoenix without a decision provider. Commands fall back to sentence matching, and {{label:settings.aiDecisionsHeading}} is disabled.

A decision provider can also answer the Evaluate action that your automations and scripts run. See [{{label:settings.aiDecisionsHeading}}](guide:window.settingsHome#ai-decisions).

Health also uses it to read release notes for pending updates. If there's no Health model, or that model gives no usable review, the decision provider judges Health's findings instead. These requests also count toward the [hourly limit on decision requests](guide:#decision-request-limit).

Related: [How a command is routed](guide:topic.commandRouting)

### {{label:routing.decisionThreshold}} {#decision-threshold}

How sure the decision provider must be to carry out a command: 0.70 to 1.00. Less certain commands go to your main AI model. Each account keeps its own threshold, which shows when you select the account.

Until you set it, the threshold follows the account's model. A model that Phoenix has tested starts at the value that suited it, whichever provider serves it. Any other model starts at 0.90, and the account's options say it's untested.

A lower threshold sends fewer commands to your main AI model. Depending on the model, it might also let more mistakes through.

The decision provider checks a follow-up command against the conversation. That check always needs at least 0.90, whatever the threshold, but the threshold still applies when the provider chooses the device and action.

## {{label:routing.connectionSettings}} {#decision-connection}

These limits apply while a decision provider is in use.

### {{label:routing.decisionBudget}} {#decision-timeout}

How long Phoenix waits for the decision provider, from 250 to 30,000 milliseconds (default 5,000). If the prompt times out, the request goes to your main AI model as usual. A local server that has to load the model first might take longer than the default, so the request times out.

### {{label:routing.requestLimit}} {#decision-request-limit}

The maximum decision requests Phoenix can send per hour. Set to 0 (default) for no limit. Every use of the decision provider increases the count, including failed requests.

When the limit is reached, commands go to your main AI model until the hour ends.
