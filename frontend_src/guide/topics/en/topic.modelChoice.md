---
{ "id": "topic.modelChoice", "title": "How Phoenix Picks a Model", "parent": "window.settingsProviders", "order": 11, "keywords": ["model", "newest model", "retired model", "deprecated model", "successor"], "sectionKeywords": { "automatic": ["preview", "Gemini", "newer model"], "retired": ["retirement", "successor", "free model", "Ollama", "Haiku", "warning"] } }
---
Each AI provider account uses **{{label:settings.agentcliModelAuto}}** or a model you select with [{{label:settings.accountChangeModel}}](guide:window.settingsProviders#change-model).

## {{label:settings.agentcliModelAuto}} {#automatic}

Uses a current model suited to agent work. It prefers stable models to previews and skips models announced for retirement.

Google still lists some older Gemini models, but a newer model answers in their place, at its own prices. The account's options and the model list name the model that answers, and **{{label:settings.agentcliModelAuto}}** skips the older ones.

Phoenix reloads each account's model list on a schedule, so **{{label:settings.agentcliModelAuto}}** can move to a newer model.

Related: [{{label:settings.catalogChecks}}](guide:window.settingsProviders#catalog-checks)

## When a provider retires a model {#retired}

If you pick a model yourself, Phoenix keeps it until the provider retires it. After that, Phoenix switches to the successor the provider names. Without one, it uses the newest model of the same family. If the family has no other model, it uses the newest model of the same tier, such as another Haiku model.

If there's none, Phoenix keeps the retired model and shows a warning. Select another model.

Phoenix replaces a model whose name ends in `:free` only with another free model. On a local Ollama server, Phoenix switches only within the family, and **{{label:settings.agentcliModelAuto}}** never chooses a cloud model there.
