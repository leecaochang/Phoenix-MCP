---
{ "id": "topic.mesaRules", "title": "How MESA Decides", "parent": "workspace.mesa", "order": 10, "keywords": ["MESA", "policy", "safety", "inheritance", "precedence"], "sectionKeywords": { "levels": ["inherit", "main device", "parent device", "scope"], "combining": ["most restrictive", "conflict", "loosen", "override"], "baseline": ["default", "unprofiled", "built-in", "deployment defaults"], "modes": ["advisory", "enforced", "off", "warn", "block"], "privacy": ["restricted", "sensitive", "deny"] }, "covers": ["custom_components/phoenix_mcp/mesa.py", "custom_components/phoenix_mcp/mesa_core/conflict.py", "custom_components/phoenix_mcp/mesa_core/inheritance.py", "custom_components/phoenix_mcp/mesa_core/profile.py", "custom_components/phoenix_mcp/mesa_core/enforcer.py"] }
---
MESA checks every action an agent takes on a device, after the access key has allowed it. A profile describes how careful to be with what it covers.

MESA is an open specification. Phoenix includes mesa-core, its reference implementation, whose source is on [GitHub](https://github.com/leecaochang/mesa-core).

Related: [What MESA Covers and Keeps](guide:topic.mesaCoverage)

## Levels {#levels}

A profile covers one of these levels. When an agent acts on an entity, MESA gathers every profile that covers it, most specific first:

- **{{label:mesa.scopeLabelEntity}}**: the entity itself.
- **{{label:mesa.scopeLabelDevice}}**: the device the entity belongs to, including entities the device gains later. It also covers the device's entities that are disabled in Home Assistant.
- **{{label:mesa.scopeLabelParentDevice}}**: for a device that's part of a larger one, the larger device's profile. A hub that a device connects through doesn't count.
- **{{label:mesa.scopeLabelArea}}**: the entity's area, or else its device's area.
- **{{label:mesa.scopeLabelIntegration}}**: the integration that created the entity, such as hue.
- **{{label:mesa.scopeLabelDomain}}**: every entity of one kind, such as every lock.

Add profiles for these levels in {{label:workspace.profileEditor}}. For {{label:mesa.scopeLabelParentDevice}}, add a {{label:mesa.scopeLabelDevice}} profile to the larger device instead, and its parts pick it up.

## How profiles combine {#combining}

MESA combines profiles field by field, not profile by profile.

- {{label:mesa.fieldControlMode}}: the most restrictive mode any level sets wins. A specific profile can't loosen a broader one, except through the entity override. If the lock domain is {{label:mesa.modeProhibited}}, a lock set to {{label:mesa.modeAutonomous}} stays {{label:mesa.modeProhibited}}.
- {{label:mesa.fieldPrivacyLevel}}: the most restrictive level wins, in the same way.
- {{label:mesa.fieldTriggersAutomations}}: if any level sets {{label:mesa.trigLikely}}, that wins, and only an imported entity override can lift it. Otherwise the most specific level wins.
- Everything else: the most specific level wins.

For {{label:mesa.fieldTriggersAutomations}} and everything else, who set a value counts first. A value that a person or the device's maker wrote, or that a person confirmed, beats an unconfirmed one, such as an AI's guess.

The one way to loosen a control mode is an entity override with a written reason. It can turn {{label:mesa.modeConfirm}} into {{label:mesa.modeAutonomous}}, but never relaxes {{label:mesa.modeProhibited}} or {{label:mesa.modeReadOnly}}. {{label:workspace.profileEditor}} can't set it. It arrives only by import.

Related: [{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution)

## The built-in baseline {#baseline}

An entity that no profile covers follows a built-in baseline: lights are {{label:mesa.modeAutonomous}}, locks and alarm panels are {{label:mesa.modeProhibited}}, and everything else is {{label:mesa.modeConfirm}}.

A profile changes that:

- A profile that sets a control mode replaces the baseline, even when it's looser. A {{label:mesa.modeConfirm}} profile on a lock makes the lock {{label:mesa.modeConfirm}} instead of {{label:mesa.modeProhibited}}.
- Only an entity, device, or domain profile can loosen a {{label:mesa.modeProhibited}} or {{label:mesa.modeReadOnly}} baseline. An area, main device, or integration profile can only make it stricter, so a lock in an {{label:mesa.modeAutonomous}} area stays {{label:mesa.modeProhibited}}.
- A profile that leaves control mode unset keeps the baseline, but anything {{label:mesa.modeAutonomous}} becomes {{label:mesa.modeConfirm}}. A tags-only profile on a light makes that light need confirmation.

So an {{label:mesa.modeAutonomous}} domain profile for locks makes every lock {{label:mesa.modeAutonomous}}, unless a stricter profile covers it. Check a profile's effect in [{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution) before you rely on it.

Deployment defaults can replace the built-in baseline for entities that no profile covers. They come from an imported archive, and {{label:workspace.profileEditor}} can't edit them.

## Profiles that integrations ship {#integration-profiles}

A custom integration can include its own profile, a `mesa_profile.json` file in its folder. Each time Phoenix starts, it adds that file as the integration's profile without asking you.

Such a profile can loosen the baseline, but not a {{label:mesa.modeProhibited}} or {{label:mesa.modeReadOnly}} one. For example, if an integration's file sets {{label:mesa.modeAutonomous}}, its switches become {{label:mesa.modeAutonomous}}, but its locks stay {{label:mesa.modeProhibited}}. In [{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution), {{label:mesa.colOrigin}} shows {{label:mesa.originDeveloper}} for these values.

To override it, save your own profile for that integration. Phoenix leaves your profile in place and skips the integration's file.

## What happens when an action breaks a rule {#modes}

What MESA does depends on **{{label:settings.mesaModeLabel}}** in [{{label:workspace.safety}}](guide:window.settingsSafety#mesa-mode), and on the profile's own **{{label:mesa.fieldEnforcement}}**.

- **{{label:settings.mesaModeOff}}**: MESA allows everything.
- **{{label:settings.mesaModeAdvisory}}** (default): {{label:mesa.modeProhibited}} actions and broken limits only warn the agent, and {{label:mesa.modeConfirm}} actions run without approval. {{label:mesa.modeReadOnly}} entities and privacy denials still block.
- **{{label:settings.mesaModeEnforced}}**: MESA blocks {{label:mesa.modeProhibited}} and {{label:mesa.modeReadOnly}} actions and broken limits. {{label:mesa.modeConfirm}} actions wait for your approval.

Related: [How an approval works](guide:topic.approvalLifecycle)

A profile set to {{label:mesa.modeEnforced}} keeps its rules in force while the setting is {{label:settings.mesaModeAdvisory}}, but not while it's {{label:settings.mesaModeOff}}.

When an action targets several entities, MESA drops the blocked ones and the action runs on the rest. A warning or a block reaches the agent with the reason.

A group is different. If MESA blocks one member, it blocks the whole group. If a member needs confirmation, the whole group waits for your approval. A Switch as X entity works the same way, through the switch behind it.

## Privacy {#privacy}

If an {{label:mesa.modeAutonomous}} entity's privacy level is {{label:mesa.privRestricted}}, MESA treats it as {{label:mesa.modeConfirm}}. People are always at least {{label:mesa.privSensitive}}.

An imported profile can also deny access to certain personas. In every mode except {{label:settings.mesaModeOff}}, that denial blocks actions, as well as reading camera and image entity pictures.
