---
{ "id": "window.chatRoutingStatistics", "title": "{{label:routingStats.chatWindow}}", "parent": "window.settingsChat", "order": 1, "covers": ["frontend_src/components/RoutingStatistics.tsx"] }
---
This window shows how many {{label:agentchat.title}} messages since the last reset went to Home Assistant's sentence matching, the decision provider, or your AI model. Open it with **{{label:routingStats.show}}** in the {{label:settings.agentcliCard}} window, or from **{{label:workspace.options}}**.

Every {{label:agentchat.title}} message counts, even with **{{label:routing.enableChat}}** off. {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, and external apps don't count.

Related: [Reading the statistics](guide:topic.routingStatistics), [{{label:routing.enableChat}}](guide:window.settingsChat#chat-commands)
