---
{ "id": "topic.permissionResolution", "title": "How a Permission Is Decided", "parent": "window.permissions", "order": 1, "keywords": ["precedence", "inheritance", "resolve", "why denied"], "sectionKeywords": { "examples": ["example", "worked example", "recipe"], "indirect": ["indirect control", "automation", "script", "scene", "trigger", "!"], "always-blocked": ["blocked", "never", "phoenix_mcp", "internal sensors"] }, "covers": ["custom_components/phoenix_mcp/policy_engine.py", "custom_components/phoenix_mcp/device_semantics.py"] }
---
Phoenix decides every request on an access key the same way, whichever app or feature sends it. The {{label:settings.healthLabel}} has [its own access](guide:topic.healthAccess) instead.

## The order {#order}

1. An entity that doesn't exist is {{label:perms.stateNotFound}}.
2. Phoenix's own entities are never reachable.
3. A {{label:personas.home_companion.label}} key reaches only its household devices.
4. A pass-through key skips the tree and can read and control everything else. If you limit the key, it reaches only Assist-exposed entities.
5. Otherwise Phoenix reads the tree: the entity, its device, the main device it's part of (if any), then its domain.
6. Last, [guardrails](guide:window.guardrails) apply to every key, pass-through included. {{label:rules.modeHide}} blocks the entity, and {{label:rules.modeReadOnly}} allows only reading.

## Deny wins {#deny}

A {{label:perms.letterRed}} at any level of the tree denies access, even when the entity itself is set to {{label:perms.letterGreen}}.

Phoenix also refuses a group with a {{label:perms.letterRed}} member, because acting on the group would reach that member. In a wider request, such as a whole area, Phoenix leaves the group out and acts on the rest. A Switch as X entity counts as a group holding the switch behind it. Scenes, scripts, and automations don't count as groups.

## The nearest grant decides {#nearest}

Otherwise the nearest {{label:perms.letterYellow}} or {{label:perms.letterGreen}} decides. Phoenix checks the entity's own setting first, then the settings on its device, main device, and domain, in that order. If every level is {{label:perms.letterGrey}}, the answer is {{label:perms.stateNoAccess}}.

## Examples {#examples}

### Read every light, control one room {#example-one-room}

Set the light domain to {{label:perms.letterYellow}} and the living room light to {{label:perms.letterGreen}}. Every other light is {{label:perms.stateRead}}. The living room light is {{label:perms.stateWrite}}, because its own setting is nearest.

### Control every light except one bedroom {#example-except}

Set the light domain to {{label:perms.letterGreen}} and the guest bedroom's device to {{label:perms.letterRed}}. Every other light is {{label:perms.stateWrite}}, and the bedroom's lights are {{label:perms.stateDeny}}.

### Block one sensor on a device you allow {#example-one-sensor}

Set the media player's device to {{label:perms.letterGreen}} and its signal strength sensor to {{label:perms.letterRed}}. The agent controls the player but can't see that sensor.

## Assist and the {{label:settings.voiceCard}} {#household}

When someone speaks to Assist or the {{label:settings.voiceCard}}, Phoenix also limits the result to what that Home Assistant user can see and control.

Related: [Capabilities for household speakers](guide:topic.tools#household)

## Disabled entities {#registry-only}

On a key that uses the tree, a disabled entity or one with no current state is visible only through a grant on its device or domain.

## What the tree shows {#tree-label}

After each name, the tree shows the result of these rules and, on a {{label:personas.home_companion.label}} key, that persona's limits. Devices the key can't reach show {{label:perms.stateNoAccess}}, and {{label:perms.letterGreen}} on a sensor shows {{label:perms.stateRead}}. The result is the same whoever is speaking. The tree shows guardrails as [badges](guide:window.permissions#guardrails) instead.

## Control through automations, scripts, and scenes {#indirect}

An automation, script, or scene runs as Home Assistant, not as the agent. So {{label:perms.letterGreen}} on one of them lets an agent trigger actions its own key can't reach. For example, a key with {{label:perms.letterRed}} on a door lock can still unlock it by running an automation that does. A [guardrail](guide:window.guardrails#which-rule) on the lock can stop that.

{{label:perms.letterYellow}} is safe for automations, scripts, and scenes: the agent can see them but can't run them. The tree marks these domains with "!".

To guard a trigger, set the automation, script, or scene to {{label:rules.modeConfirm}} in [{{label:workspace.guardrails}}](guide:window.guardrails). Each run an agent starts waits for your approval. If its steps act on an entity set to {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}, Phoenix refuses the run instead.

An approval covers only the entities the agent asked for and their group members. If the agent starts a script, scene, or automation, guardrails also check what its steps act on, and the approval covers those entities too. If the entities change before you approve, for example because a group gets a new member, the agent must ask again.

An entity the agent names in a run's inputs [needs the same access as a target](guide:topic.tools#actions). Phoenix sees only what an input names outright, so a script that builds an entity ID from parts gets past this.

Phoenix checks inputs on `script.turn_on`, on a script run by name, and on `automation.trigger`. It checks them whether the script is chosen by its ID, an area, or a device.

`homeassistant.turn_on`, `turn_off`, and `toggle` hand their data to a script unchecked. So Phoenix runs them on a script only when the call carries no data.

Some helpers also act as Home Assistant, such as Generic Thermostat, Generic Hygrostat, and Template helpers. The tree doesn't look through them to what they drive. [Guardrails](guide:window.guardrails#which-rule) do, unless you set {{label:rules.modeAllow}} on the helper itself.

Related: [Automations and scripts](guide:topic.tools#automations)

## Always blocked {#always-blocked}

Whatever the tree says, and even with pass-through, no key can reach Phoenix's own entities, such as its access key sensors. Phoenix also removes secrets from attributes.

Related: [What agents never see](guide:topic.security#hidden)
