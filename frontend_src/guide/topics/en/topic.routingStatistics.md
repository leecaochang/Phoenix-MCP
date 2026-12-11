---
{ "id": "topic.routingStatistics", "title": "Reading Routing Statistics", "parent": "window.settingsChat", "order": 2, "keywords": ["counts", "percentage", "tokens", "usage", "reset"], "covers": ["frontend_src/components/RoutingStatistics.tsx", "custom_components/phoenix_mcp/routing/routing_statistics.py", "custom_components/phoenix_mcp/routing/chat_routing_history.py", "custom_components/phoenix_mcp/routing/decision_metrics.py"] }
---
Routing statistics show how often Phoenix handled a message without your AI model. They also show the tokens that the decision provider and your AI model used. Phoenix counts {{label:agentchat.title}}, the {{label:settings.voiceCard}}, and the Evaluate action separately.

## The headline {#headline}

The percentage at the top is the share of messages handled by sentence matching or the decision provider. The higher it is, the fewer messages you pay your AI model to handle.

## The counts {#counts}

Phoenix counts each message by how it ended. The {{label:routingStats.provider}} row is the exception, because it counts every message that used your AI model at any point.

If sentence matching asks which device you meant, Phoenix counts your answer, not the message that led to the question.

- {{label:routingStats.local}}: Home Assistant's sentence matching carried it out.
- {{label:routingStats.decision}}: Phoenix carried it out through the decision provider.
- {{label:routingStats.provider}}: your AI model took part, whatever happened next.
- {{label:routingStats.pending}}: the reply said the request was waiting for your approval. The count doesn't change after you decide.
- {{label:routingStats.failed}} and {{label:routingStats.cancelled}}: messages that didn't finish.

A message that used your AI model and then failed, was cancelled, or ended waiting for approval counts in two rows. The rows can then add up to more than the number of messages.

## Evaluate {#evaluate}

The {{label:routingStats.aiTaskWindow}} window counts the Evaluate actions that the [{{label:settings.aiDecisionsHeading}} entity](guide:window.settingsHome#ai-decisions) handled, not data generation. Its headline is the number of Evaluate actions.

- {{label:routingStats.evaluated}}: the decision provider answered.
- {{label:routingStats.refused}}: the {{label:settings.aiDecisionsHeading}} entity turned the action down, for example because the person can't control it or the limit on decision requests was reached.
- {{label:routingStats.failed}} and {{label:routingStats.cancelled}}: actions that didn't finish.

The {{label:routingStats.aiTaskWindow}} window shows decision tokens only.

## Tokens {#tokens}

The token rows total what the decision provider and your AI model reported using. Providers don't always report usage. Below the totals, the window shows how many requests had no usage report.

## Refresh and reset {#refresh-and-reset}

**{{label:common.refresh}}** loads the latest counts. After you confirm, **{{label:routingStats.reset}}** sets this window's counts back to zero. Phoenix leaves messages that are still in progress at that moment out of the new counts.

Counts survive a restart. Deleting core data in [{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core) clears them.
