---
{ "id": "topic.decisionProviders", "title": "Choosing a Decision Provider", "parent": "window.settingsProviders", "order": 13, "keywords": ["decision model", "fast path", "simple commands"], "sectionKeywords": { "providers": ["TypeSafe", "JEV", "jev-preview", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "account ID", "OpenAI Decisions", "gpt-6-luna", "Microsoft-Decision-1", "Local / System One", "Ollama", "llama.cpp", "OLLAMA_KEEP_ALIVE", "num_ctx", "num_batch"], "differences": ["follow-up", "conversation", "number", "brightness", "light", "state"] } }
---
A decision provider carries out simple commands so your main AI model doesn't have to. Add its account and select it in [{{label:routing.providerSection}}](guide:window.settingsProviders#decision-provider).

## Providers {#providers}

Choose from these decision providers:

- Cloudflare / Clef: Clef or Clef Flash on Workers AI, with your Cloudflare account ID and an API token.
- Google / Gemini Decision: Google's Gemini Decision model, with a Gemini API key.
- {{label:settings.providerLocalSystemOne}}: a decision model on your server, such as Ollama or llama.cpp. For Ollama, set `OLLAMA_KEEP_ALIVE` to keep the model loaded, and raise `num_ctx` to `16384`. For the `d3` model, raise `num_batch` too.
- Microsoft / Decision: Microsoft-Decision-1 in Azure AI Foundry, with your resource's endpoint and key.
- OpenAI / Decisions: OpenAI's gpt-6-luna decision model, with an OpenAI API key.
- OpenCode / System One: JEV, Gemini Decision, or GPT Luna Decision, with an OpenCode Console API key.
- TypeSafe / JEV: TypeSafe's JEV model, with a TypeSafe API key. Its jev-preview model only observes and never carries out commands.

## Follow-ups and numbers {#differences}

Every decision provider except Microsoft / Decision also handles follow-up messages that depend on the conversation. With {{label:settings.providerLocalSystemOne}}, only the `clef` model does. It handles a follow-up that sentence matching recognizes, or one that says "it" instead of naming the device. Other follow-ups go to your main AI model.

{{label:settings.providerLocalSystemOne}} and Microsoft / Decision only turn a light on or off, or read the state of a device you name. They pass every other command, such as one with a number, to your main AI model.

Related: [Follow-up messages](guide:topic.commandRouting#follow-ups)
