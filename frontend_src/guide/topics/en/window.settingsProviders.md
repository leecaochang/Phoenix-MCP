---
{ "id": "window.settingsProviders", "title": "{{label:workspace.aiProviders}}", "parent": "workspace.settings", "order": 1, "keywords": ["API key", "model", "LLM", "account", "credit", "TypeSafe", "JEV", "Clef", "Gemini Decision"], "sectionKeywords": { "provider-add": ["new account", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "offline", "local model", "price", "pricing", "billing", "free tier", "tokens per minute"], "decision-threshold": ["threshold", "confidence", "probability", "0.90"], "decision-provider": ["TypeSafe", "JEV", "fast path", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "account ID", "OpenAI Decisions", "gpt-6-luna", "Local / System One", "llama.cpp", "OLLAMA_KEEP_ALIVE"], "tool-loading": ["load_tools", "deferred tools", "tool search", "tokens", "too many tools", "context"] }, "covers": ["frontend_src/components/LlmProviderSettings.tsx", "frontend_src/components/ProviderAddForm.tsx", "frontend_src/components/DecisionProviderSettings.tsx", "custom_components/phoenix_mcp/tool_loading.py", "custom_components/phoenix_mcp/model_selection.py", "custom_components/phoenix_mcp/routing/decision_budget.py"] }
---
Add the AI accounts Phoenix uses. Each account needs an API key or, for a local model, a server address.

{{label:shell.agentChat}}, the {{label:settings.voiceCard}}, and {{label:settings.aiTaskCard}} each use one of these accounts, with a model you choose. They send the conversation and tool results to that provider. {{label:settings.aiImageCard}} also uses an account, with its image model. It sends the provider only the task's instructions and any source pictures.

Related: [What leaves your home](guide:topic.security#leaves-home)

## Accounts {#provider-accounts}

Lists every account with its provider and default model. Select an account to show its options, and select it again to hide them.

If something is wrong with an account, such as a model the provider no longer offers, a warning appears in its options.

### {{label:settings.accountChangeModel}} {#change-model}

Select one of the models the provider offers. Models that can't use tools are grayed out, because Phoenix needs tools to act.

**{{label:settings.agentcliModelAuto}}** uses a current model suited to agent work. It skips previews and models announced for retirement. If you pick a model yourself, Phoenix keeps it until the provider retires it.

After that, Phoenix switches to the successor the provider names. Without one, it uses the newest model of the same family, or else of the same tier, such as another Haiku model.

If there's none, Phoenix keeps the retired model and shows a warning so you can select another model.

Phoenix replaces a model whose name ends in `:free` only with another free model. On a local Ollama server, Phoenix switches only within the family, and **{{label:settings.agentcliModelAuto}}** never chooses a cloud model there.

Google still lists some older Gemini models, but a newer model answers in their place, at its own prices. The account's options and the model list name the model that answers. **{{label:settings.agentcliModelAuto}}** skips these models.

When **{{label:settings.agentcliVerifyOptions}}** is on, saving also checks which options the model supports. This uses a little API credit.

### {{label:settings.accountRefreshModels}} {#refresh-models}

Reloads the provider's list of models. This uses no tokens. On a local Ollama server, Phoenix asks about each model in turn.

### {{label:settings.accountCheckOptions}} {#check-options}

Finds out which thinking levels the model supports and whether it can read images, by sending it a few very short requests.

This uses a little credit, so Phoenix asks first. Hover over the button to see when it last ran.

Microsoft Azure, Amazon Bedrock, Infron, NVIDIA NIM, OpenCode, and Tencent Cloud TokenHub show no thinking levels for a model until it's checked. When you select such a model in Agent Chat's dropdown, Agent Chat checks it once without asking.

### Removing an account {#remove-account}

Deletes the account and its stored key after you confirm.

If the Voice Agent, {{label:settings.aiTaskCard}}, or {{label:settings.aiImageCard}} used the account, they lose it. Phoenix also removes the Assist assistant and the entities it created for them. Home Assistant keeps the assistant if it's the only one.

Related: [Voice Agent](guide:window.settingsHome#voice-agent), [{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task), [{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)

### {{label:settings.toolLoadingLabel}} {#tool-loading}

Decides how Agent Chat, the Voice Agent, and {{label:settings.aiTaskCard}} give this account's model the access key's tools.

**{{label:settings.toolLoadingAuto}}** (default) sends a small set of everyday tools and lists the rest by group. The model loads more when a request needs them. Phoenix does this when the access key has many or large tools, or more tools than the provider accepts. Otherwise, Phoenix sends every tool at once.

Loading in parts sends far fewer tokens with each request, with the same results. A request that needs a tool not loaded yet takes one extra step. The Voice Agent starts with the device control tools, so spoken commands don't wait for that step.

**{{label:settings.toolLoadingAlways}}** loads in parts however few tools the key has. **{{label:settings.toolLoadingNever}}** sends every tool each time, except to [providers that accept only 128 tools](guide:topic.aiProviders#tool-limits).

Loading tools in parts never gives the model more access, and Phoenix checks every call as usual. The {{label:settings.toolLoadingLabel}} setting doesn't affect {{label:personas.home_companion.label}} keys.

## Adding an account {#provider-add}

1. Select **{{label:settings.addAccount}}** on the toolbar to show the providers.
2. Select a provider and fill in its fields. Select **{{label:settings.showSecret}}** to check the API key you pasted.
3. Select **{{label:settings.agentcliValidate}}**. This checks the details with the provider, but saves nothing yet.
4. Select a model, or keep **{{label:settings.agentcliModelAuto}}**. Then select **{{label:settings.agentcliDone}}**.

If you change a field after validating, validate again. Phoenix checks the details once more before it saves the account.

Most providers need only an API key, and some also ask for a region, a plan, an address, or an account ID. Some plans and free tiers don't work with Phoenix.

Related: [AI Provider Requirements](guide:topic.aiProviders)

## {{label:settings.catalogChecks}} {#catalog-checks}

Phoenix reloads each AI account's model list on a schedule. This keeps the lists up to date, so **{{label:settings.agentcliModelAuto}}** can move to a newer model.

### {{label:settings.providerChecksLabel}} {#provider-checks}

Reloads any model list older than the period set in **{{label:settings.providerChecksHoursLabel}}**. This uses no tokens. On by default.

When it's off, Phoenix still reads a list for a new account, when a provider reports a missing model, and when you switch to **{{label:settings.agentcliModelAuto}}**.

### {{label:settings.providerChecksHoursLabel}} {#provider-checks-hours}

How old a model list gets before Phoenix reloads it: 6 to 720 hours (default 24). A shorter period picks up new models sooner.

## {{label:routing.providerSection}} {#decision-provider}

A decision provider is a small, fast model that carries out simple commands, so your main AI model doesn't have to. It saves the cost and the wait of a full model turn.

It works with **{{label:routing.enableChat}}** and **{{label:routing.enableVoice}}**. Phoenix tries Home Assistant's own sentence matching first. The decision provider handles the commands that sentence matching misses.

Choose from these decision providers:

- Cloudflare / Clef: Clef or Clef Flash on Workers AI, with your Cloudflare account ID and an API token.
- Google / Gemini Decision: Google's Gemini Decision model, with a Gemini API key.
- {{label:settings.providerLocalSystemOne}}: a decision model on your server, such as Ollama or llama.cpp. For Ollama, set `OLLAMA_KEEP_ALIVE` to keep the model loaded, and raise `num_ctx` to `16384`. For the `d3` model, raise `num_batch` too.
- Microsoft / Decision: Microsoft-Decision-1 in Azure AI Foundry, with your resource's endpoint and key.
- OpenAI / Decisions: OpenAI's gpt-6-luna decision model, with an OpenAI API key.
- OpenCode / System One: JEV, Gemini Decision, or GPT Luna Decision, with an OpenCode Console API key.
- TypeSafe / JEV: TypeSafe's JEV model, with a TypeSafe API key. Its jev-preview model only observes and never carries out commands.

Add an account and select its model, which shows beside the account's name. Phoenix uses only one decision provider at a time, but you can add several accounts for a local server, one for each of its models.

A decision account is separate from any AI provider account from the same company. If you already use that key for an AI provider account, add it here again.

Every decision provider except Microsoft / Decision also handles follow-up messages that depend on the conversation. With {{label:settings.providerLocalSystemOne}}, only the clef model handles them. See [Follow-up messages](guide:topic.commandRouting#follow-ups). {{label:settings.providerLocalSystemOne}} and Microsoft / Decision also pass commands with a number, such as a brightness level, to your main AI model.

To use a decision provider, select its account. To rely on sentence matching alone, select **{{label:routing.noProvider}}**.

Select an account to show its options for changing its model, setting its threshold, or removing it. Select it again to hide them.

Removing the account in use leaves Phoenix without a decision provider. Commands fall back to sentence matching, and {{label:settings.aiDecisionsHeading}} turns off.

A decision provider can also answer the Evaluate action that your automations and scripts run. See [{{label:settings.aiDecisionsHeading}}](guide:window.settingsHome#ai-decisions).

Health also uses it to read release notes for pending updates. If there's no Health model, or that model gives no usable review, the decision provider judges Health's findings instead. These requests also count toward the [hourly limit on decision requests](guide:#decision-request-limit).

Related: [How a command is routed](guide:topic.commandRouting)

### {{label:routing.decisionThreshold}} {#decision-threshold}

How sure the decision provider must be to carry out a command: 0.70 to 1.00 (default 0.90). Less certain commands go to your main AI model. Each account keeps its own threshold, which shows when you select the account.

A lower threshold sends fewer commands to your main AI model. Depending on the model, it might also let more mistakes through.

The decision provider first checks a follow-up against the conversation. It checks whether the message is a real request, whether an earlier instruction rules it out, and what "it" refers to. That check always needs at least 0.90, whatever the threshold.

The threshold still applies when the provider chooses the device and action.

## {{label:routing.connectionSettings}} {#decision-connection}

These limits apply while a decision provider is in use.

### {{label:routing.decisionBudget}} {#decision-timeout}

How long Phoenix waits for the decision provider, from 250 to 30,000 milliseconds (default 5,000). If the prompt times out, the request goes to your main AI model as usual.

### {{label:routing.requestLimit}} {#decision-request-limit}

The maximum decision requests Phoenix can send per hour. Set to 0 (default) for no limit. Every use of the decision provider increases the count, including failed requests.

When the limit is reached, commands go to your main AI model until the hour ends.
