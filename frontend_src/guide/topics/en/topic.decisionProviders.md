---
{ "id": "topic.decisionProviders", "title": "Choosing a Decision Provider", "parent": "window.settingsProviders", "order": 13, "keywords": ["decision model", "fast path", "simple commands"], "sectionKeywords": { "providers": ["TypeSafe", "JEV", "jev-preview", "jev-1.16.0", "OpenCode", "System One", "Gemini Decision", "Gemini Decision 2", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "Clef 2", "Clef Omni", "account ID", "OpenAI Decisions", "gpt-6-luna", "Microsoft-Decision-1", "Perplexity", "Decider", "pplx-decider", "Liquid", "d1.3", "NVIDIA", "Nemotron", "OpenRouter", "Local / System One", "Ollama", "llama.cpp", "OLLAMA_KEEP_ALIVE", "num_ctx", "num_batch"], "observe": ["observe", "not tested", "newer model", "calibration"], "differences": ["follow-up", "conversation", "number", "brightness", "light", "state"] } }
---
A decision provider carries out simple commands so your main AI model doesn't have to. Add its account and select it in [{{label:routing.providerSection}}](guide:window.settingsProviders#decision-provider).

## Providers {#providers}

Choose from these decision providers:

- Cloudflare: Clef, Clef Flash, Clef 2, or Clef Omni on Workers AI, with your Cloudflare account ID and an API token.
- Google: Gemini Decision 1 or 2, with a Gemini API key.
- Liquid: Liquid's d1 models, such as d1.3, with a Liquid API key.
- {{label:settings.providerLocalSystemOne}}: a decision model on your server, such as Ollama or llama.cpp. For Ollama, set `OLLAMA_KEEP_ALIVE` to keep the model loaded, and raise `num_ctx` to `16384`. For the `d3` model, raise `num_batch` too.
- Microsoft: Microsoft-Decision-1 in Azure AI Foundry, with your resource's endpoint and key.
- NVIDIA: Nemotron 3.5 Decision or Perplexity Decider 1.3, with an NVIDIA API key.
- OpenAI: OpenAI's gpt-6-luna decision model, with an OpenAI API key.
- OpenCode: JEV, Gemini Decision, or GPT Luna Decision, with an OpenCode Console API key.
- OpenRouter: decision models from many companies, such as Gemini Decision 2 or Liquid d1.3, with an OpenRouter API key.
- Perplexity: Decider 1.3 or Decider Flash 1.3, with a Perplexity API key.
- TypeSafe: TypeSafe's JEV model, with a TypeSafe API key. Its jev-preview model only observes.

## Models that only observe {#observe}

Phoenix carries out commands only with models it has tested. A model it hasn't tested still answers the Evaluate action and {{label:settings.healthLabel}}. Commands that sentence matching misses go to your main AI model.

These models only observe:

- Every model from Liquid, NVIDIA, OpenRouter, and Perplexity
- Gemini Decision 2, from Google or OpenCode
- Clef 2 and Clef Omni
- JEV 1.14 and 1.16, from TypeSafe or OpenCode
- A Microsoft deployment of a model newer than Microsoft-Decision-1

A newer version of a model might be more or less confident in its answers. If you switch versions, check the [{{label:routing.decisionThreshold}}](guide:window.settingsProviders#decision-threshold) again.

## Follow-ups and numbers {#differences}

Every model that carries out commands, except Microsoft's, also handles follow-up messages that depend on the conversation. With {{label:settings.providerLocalSystemOne}}, only the `clef` model does. It handles a follow-up that sentence matching recognizes, or one that says "it" instead of naming the device. Other follow-ups go to your main AI model.

{{label:settings.providerLocalSystemOne}} and Microsoft only turn a light on or off, or read the state of a device you name. They pass every other command, such as one with a number, to your main AI model.

Related: [Follow-up messages](guide:topic.commandRouting#follow-ups)
