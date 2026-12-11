---
{ "id": "topic.toolLoading", "title": "Loading Tools in Parts", "parent": "window.settingsProviders", "order": 12, "keywords": ["load_tools", "deferred tools", "tool search", "tokens", "too many tools", "context"], "sectionKeywords": { "parts": ["everyday tools", "tool groups"], "effect": ["cost", "extra step", "access"] } }
---
[{{label:settings.toolLoadingLabel}}](guide:window.settingsProviders#tool-loading) decides when Phoenix gives an account's model the access key's tools in parts instead of all at once.

## What the model gets {#parts}

Phoenix sends a small set of everyday tools and lists the rest by group. The model loads more when a request needs them.

Some providers accept at most 128 tools per request, and Phoenix applies the same limit to several others. For all of these, Phoenix loads tools in parts when the key has more than 128, whatever the setting.

Related: [Tool limits](guide:topic.aiProviders#tool-limits)

## What it changes {#effect}

Loading in parts sends fewer tokens with each request. A request that needs a tool not loaded yet takes one extra step. If the key's tools fit within the provider's limit, the {{label:settings.voiceCard}} starts with the device control tools, so spoken commands don't wait for that step.

Loading tools in parts never gives the model more access, and Phoenix checks every call as usual.
