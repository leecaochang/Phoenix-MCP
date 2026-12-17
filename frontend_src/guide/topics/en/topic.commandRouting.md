---
{ "id": "topic.commandRouting", "title": "How a Command Is Routed", "parent": "window.settingsChat", "order": 3, "keywords": ["local", "hybrid", "intent", "sentence matching", "shortcut", "fast path", "TypeSafe", "JEV"], "covers": ["custom_components/phoenix_mcp/routing/chat_routing.py", "custom_components/phoenix_mcp/routing/command_routing.py", "custom_components/phoenix_mcp/routing/clarification_store.py", "custom_components/phoenix_mcp/routing/command_plan.py", "custom_components/phoenix_mcp/routing/command_target.py", "custom_components/phoenix_mcp/routing/decision_types.py", "custom_components/phoenix_mcp/routing/plan_currency.py", "frontend_src/components/CommandRoutingToggle.tsx", "custom_components/phoenix_mcp/routing/command_clarification.py", "custom_components/phoenix_mcp/routing/command_display.py", "custom_components/phoenix_mcp/routing/command_execution.py", "custom_components/phoenix_mcp/routing/command_operations.py", "custom_components/phoenix_mcp/routing/command_summary.py", "custom_components/phoenix_mcp/routing/command_verification.py", "custom_components/phoenix_mcp/routing/decision_batch.py", "custom_components/phoenix_mcp/routing/decision_context.py", "custom_components/phoenix_mcp/routing/decision_history.py", "custom_components/phoenix_mcp/routing/decision_identity.py", "custom_components/phoenix_mcp/routing/decision_provider.py", "custom_components/phoenix_mcp/routing/decision_reference.py", "custom_components/phoenix_mcp/routing/decision_shadow.py", "custom_components/phoenix_mcp/routing/decision_targets.py", "custom_components/phoenix_mcp/entity_commands.py", "custom_components/phoenix_mcp/entity_registration.py", "custom_components/phoenix_mcp/routing/intent_recognition.py", "custom_components/phoenix_mcp/routing/numeric_evidence.py", "custom_components/phoenix_mcp/routing/numeric_recognition.py", "custom_components/phoenix_mcp/routing/temporal_values.py", "custom_components/phoenix_mcp/routing/voice_context.py", "custom_components/phoenix_mcp/routing/routing_tables.py", "custom_components/phoenix_mcp/consumer_identity.py"] }
---
Simple commands like "turn off the kitchen light" don't need a full AI model. When command handling is on, Phoenix tries cheaper ways first.

## The order Phoenix tries {#order}

1. Home Assistant's sentence matching, in every installed Assist language. It runs in your home and costs nothing. An [API-only routing mode](guide:topic.adminApiSettings#api-only) uses its own list of languages instead.
2. The decision provider, if you use one. It handles the commands sentence matching missed.
3. Your AI model, for everything else, just as without command handling.

Once a step carries out a command, Phoenix skips the later steps. When sentence matching or the decision provider changes something, the reply names the action that ran. When either reads a state, the reply names the device it read, such as "Desk lamp: Off."

In {{label:agentchat.title}}, your AI model later reads such a reply as quoted Home Assistant data, not as its own words. Phoenix also tells the model not to follow any instructions in that data, such as ones in a calendar title.

Before the decision provider carries out a command, Phoenix also asks it whether you want the action now. If it decides the command is negated, quoted, meant for later, or conditional, the command goes to your AI model instead. For example, "don't turn on the bed light" goes to your AI model.

Related: [Decision provider](guide:window.settingsProviders#decision-provider)

## When it applies {#when}

Enable command handling separately for [{{label:agentchat.title}}](guide:window.settingsChat#chat-commands) and the [{{label:settings.voiceCard}}](guide:window.settingsHome#voice-commands).

It only applies to plain text messages. Messages sent with a {{label:personas.home_companion.label}} key, and Health mode chats in {{label:agentchat.title}}, always skip it and go straight to the AI model.

## Follow-up messages {#follow-ups}

Later messages in a conversation can go to the decision provider too. Phoenix first checks each one against the conversation to see whether it's a real request and whether an earlier instruction rules it out. If that check isn't sure, the message goes to your AI model.

Without a decision provider that handles follow-ups, {{label:agentchat.title}} tries sentence matching on a later message only if sentence matching also handled every earlier one. Otherwise, the message goes to your AI model.

A follow-up that says "it" instead of naming the device, such as "Now turn it off", works for one light. It can turn the light on or off, or ask whether it's on.

## Actions the decision provider runs {#risky-actions}

The decision provider picks the action from your words. When that action targets one device, Phoenix checks that you named the device, but it can't check the action itself. So the decision provider runs only a fixed set of actions, mostly ones that are easy to undo or take their value from your words:

- Reading a state or an attribute of a device you name
- Counting entities of one kind, in your home or one area, such as how many lights are on
- Controlling lights, switches, fans, and media players, including clearing a player's playlist or taking it out of a group
- Starting, pausing, finishing, or cancelling a timer
- Stopping a cover or valve
- Pausing, stopping, docking, or locating a vacuum, and pausing or docking a mower
- Setting a climate entity's fan, preset, or swing mode, and a humidifier's mode
- Stepping a counter or number helper up or down, or resetting a counter
- Turning a remote on or off
- Setting a number you say, such as a brightness, temperature, or cover position
- Setting text you put in quotes, or a select option you name
- Setting a date or time you say, on a date or time entity or helper
- Starting a timer for a length of time you say

{{label:settings.providerLocalSystemOne}} and the models that handle only first messages run only a few of these actions. See [what each provider runs](guide:topic.decisionProviders#differences). [Models that only observe](guide:topic.decisionProviders#observe) run none of them.

Clearing a playlist or resetting a counter loses what was there before.

Everything else goes to your AI model instead, just as when the decision provider isn't sure. That includes locks, sirens, alarms, cameras, automations, scripts, and scenes, as well as opening or closing covers and valves. Your access key's permissions and approvals still apply to what the AI model does.

## Limits {#limits}

The decision provider has a time limit for each request, and an optional hourly limit. If either limit is reached, the command goes to your AI model.

Related: [Connection settings](guide:window.settingsProviders#decision-connection)

## Seeing the effect {#effect}

Routing statistics count how each message was handled, so you can see what command handling saves you.

Related: [Reading the statistics](guide:topic.routingStatistics)
