---
{ "id": "window.aiTaskRoutingStatistics", "title": "{{label:routingStats.aiTaskWindow}}", "parent": "window.settingsHome", "order": 3, "covers": ["frontend_src/components/RoutingStatistics.tsx", "custom_components/phoenix_mcp/routing/decision_evaluation.py"] }
---
This window shows how many Evaluate actions the {{label:settings.aiDecisionsHeading}} entity handled since the last reset, and how many decision tokens they used. Open it with **{{label:routingStats.aiTaskShow}}** in the {{label:settings.aiDecisionsHeading}} tab of [{{label:workspace.homeAssistant}}](guide:window.settingsHome), or from **{{label:workspace.options}}**.

Related: [Reading the statistics](guide:topic.routingStatistics#evaluate), [{{label:settings.aiDecisionsHeading}}](guide:window.settingsHome#ai-decisions)
