---
{ "id": "window.guardrails", "title": "{{label:workspace.guardrails}}", "parent": "workspace.guardrails", "order": 1, "keywords": ["guardrails", "global rules", "inherit", "allow", "confirm", "read-only", "hide"], "sectionKeywords": { "rules": ["inherit", "allow", "confirm", "read-only", "hide", "I A C R H"], "which-rule": ["most specific", "domain", "area", "integration", "device", "entity"], "group-by": ["filter", "group", "domains", "areas", "integrations"], "search": ["filter"], "tree": ["rows", "inherits from"], "unreadable": ["rules file", "repair"] }, "covers": ["frontend_src/views/GuardrailsView.tsx", "frontend_src/components/RuleSelector.tsx", "custom_components/phoenix_mcp/rules.py", "custom_components/phoenix_mcp/rules_gate.py", "custom_components/phoenix_mcp/stored_steps.py"] }
---
Set what every agent can do with a domain, area, integration, device, or entity. Each change saves straight away and applies to every access key, pass-through keys included.

## Guardrails {#rules}

Each row has five buttons:

- **{{label:rules.modeInherit}}**: no guardrail of its own. The row follows a less specific guardrail, as [Which guardrail applies](guide:#which-rule) explains.
- **{{label:rules.modeAllow}}**: agents can change it, even when a less specific guardrail is stricter. The access key still decides whether an agent can reach it.
- **{{label:rules.modeConfirm}}**: commands to it wait in [{{label:shell.tabApprovals}}](guide:workspace.approvals) until you approve them. Deleting it, enabling or disabling it, or changing its entity ID waits too. Changing an entity's name, icon, or labels doesn't.
- **{{label:rules.modeReadOnly}}**: agents can read it but not change it.
- **{{label:rules.modeHide}}**: agents can't see it or change it. It doesn't appear in searches or lists, and agents can't read a camera's pictures.

Select the active button again to go back to {{label:rules.modeInherit}}. Drag across rows to set many at once.

With the keyboard, a row's buttons are one Tab stop. Use the arrow keys to move between them, and press Enter or Space to set the one you're on.

## Which guardrail applies {#which-rule}

An entity follows the most specific guardrail set for it. Phoenix looks in this order and stops at the first guardrail it finds:

1. The entity.
2. Its device, then the main device that device belongs to.
3. Its area. An entity with no area of its own uses its device's area.
4. The integration that provides it.
5. Its domain, such as light or lock.

An entity with no guardrail at any level is allowed.

Home Assistant's "Change device type of a switch" helper turns a switch into a light, fan, lock, cover, siren, or valve. The switch stays. If the new entity's guardrail is stricter, the switch follows it too. To make an exception, set a guardrail on the switch itself.

An entity that controls other entities is also held to their guardrails. For example, if you hide a switch, agents can't use a template fan that turns it on. This covers:

- Groups, and entities converted from a switch
- Template entities, generic thermostats, generic hygrostats, and universal media players
- YAML lights that control a switch, and Flux switches
- Wake on LAN switches and Panasonic Viera TVs that run an action
- Devices that Home Assistant controls through an infrared or radio transmitter entity

To let agents use one of these anyway, set {{label:rules.modeAllow}} on it. That doesn't work for a group or an entity converted from a switch, so change the guardrail on what it controls instead.

When an agent starts a scene, script, or automation, Phoenix checks its guardrail and the guardrails of everything its steps act on. That includes the scripts and scenes those steps start.

If any of those guardrails is {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}, Phoenix refuses to start it. If any is {{label:rules.modeConfirm}}, or Phoenix can't read the steps, the start waits for your approval.

Changing or deleting a scene, script, or automation follows its own guardrail. Phoenix also refuses to change or delete a scene that contains an entity set to {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}.

When an agent saves a script or automation, Phoenix checks what the change adds to its steps in the same way.

Home Assistant resolves a template or `all` target only when the action runs, so Phoenix can't check it in advance. Saving a script or automation that adds or changes such an action needs your approval. When an agent later starts that script or automation, Phoenix doesn't check the target.

Guardrails don't apply when a trigger or schedule runs an automation, because no agent is involved.

They don't apply when an agent saves a blueprint either. Phoenix checks a blueprint's steps when the agent saves or starts an automation or script made from it. After an edit, automations that already use the blueprint run the new steps on their own triggers without that check. To review every edit, set [{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write) to {{label:caps.modeConfirm}}.

For example, set the Garage area to {{label:rules.modeConfirm}} and the garage light to {{label:rules.modeAllow}}. Agents then need your approval for everything in the garage except that light.

Moving an entity or device to another area can change its guardrail. If a move would give the entity a looser guardrail, Phoenix applies the entity's current guardrail to the move. An agent can't move a light out of a {{label:rules.modeReadOnly}} area, and moving it out of a {{label:rules.modeConfirm}} area needs your approval.

If you rename an entity, its guardrail stays with it. If you delete an entity and add it again with the same entity ID, the guardrail applies to the new entity. With a different ID, you need to set the guardrail again. The [Security Checkup](guide:topic.healthSecurity#checks) reports guardrails that no longer apply to anything.

When an agent sends a notification through an action with no entity, such as a phone's notify action, the guardrail on the notify domain applies.

If any guardrail is {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}, a pass-through key can't create areas, floors, labels, or categories. It also can't change an integration, device, area, or floor that has no entities, or a label or category that nothing uses.

Phoenix checks a change to a device as a whole, such as renaming it or changing a Zigbee setting, against every entity of the device. If a device has no entities, a change to it can't wait for approval, so Phoenix refuses it under any guardrail other than {{label:rules.modeAllow}}.

## {{label:selectBy.menu}} {#group-by}

Group the list by domain, area, or integration with **{{label:selectBy.menu}}**. Each group row sets the guardrail for that domain, area, or integration, with its devices and entities under it. To see only one group, choose it in the list beside **{{label:selectBy.menu}}**. **{{label:selectBy.reset}}** groups by domain again and shows every group.

Grouped by domain, a device appears under each domain it has entities in, with only those entities. Entities with no area or integration are listed under **{{label:rules.noArea}}** or **{{label:rules.noIntegration}}**. Those groups have no guardrail of their own.

If a domain, area, or integration has a guardrail but no listed device or entity, it still gets a row. Use that row to change or remove the guardrail.

## Finding things {#search}

Enter text in the filter box to find a group, device, or entity by name or ID. The match ignores case and accents, and also spaces, dots, underscores, and hyphens. Filtering only changes what's shown.

## The list {#tree}

Select a group or device to show what's in it. The text after each name shows the guardrail that applies to the row. For a row with no guardrail of its own, it says where the guardrail comes from, such as "Inherits Confirm from the lock domain".

The same rows can also be set from Home Assistant's own pages. See [{{label:settings.injectLabel}}](guide:window.settingsGeneral#inject).

## When Phoenix can't read the guardrails {#unreadable}

If Phoenix can't read the guardrails file, it shows a banner above the list and an item in [{{label:attention.title}}](guide:window.attention). Every entity stays hidden from agents until you repair the file, and you can't change guardrails in the meantime. Check the Home Assistant log for the cause. To start again with no guardrails, use [{{label:settings.wipeRulesLabel}}](guide:window.settingsSafety#wipe-rules).

Related: [How a permission is decided](guide:topic.permissionResolution), [Rule Endpoints](guide:topic.adminApiRules)
