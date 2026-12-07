---
{ "id": "window.mesaEditor", "title": "{{label:workspace.profileEditor}}", "parent": "workspace.mesa", "order": 2, "keywords": ["MESA", "edit profile"], "sectionKeywords": { "target": ["entity", "device", "area", "integration", "domain"], "tags": ["semantic tags", "capability tags"], "control-mode": ["autonomous", "confirm", "read-only", "prohibited", "unset", "approval"], "enforcement": ["advisory", "enforced"], "triggers-automations": ["likely", "trigger validation"], "effect": ["reversible", "reversibility cost", "side-effect scope"], "privacy-level": ["public", "normal", "sensitive", "restricted"], "save": ["discard", "unsaved"], "effective-resolution": ["inherited", "origin", "from", "resolution warnings"], "from-home-assistant": ["dialog", "in-context", "plus button"] }, "covers": ["frontend_src/views/MesaView.tsx", "frontend_src/views/MesaWindows.tsx", "frontend_src/components/TagInput.tsx", "frontend_src/inject/QuickAdd.tsx", "custom_components/phoenix_mcp/admin/mesa.py"] }
---
In this window, you edit the profile you selected in [{{label:workspace.mesaProfiles}}](guide:window.mesaProfiles), or set up a new one. The top line gives the kind of profile and its ID. The title names what the profile covers.

## What it covers {#target}

For a new profile, select what it covers from the list. To narrow the list, enter part of a name or ID. Capitals and accents don't matter. The list leaves out targets that already have a profile of this kind. Once you save a profile, you can't change its target.

## {{label:mesa.semanticTags}} {#tags}

Standard MESA tags that tell agents what the device is and does, such as a door lock or a heater. Tags don't change what agents can do. Add up to six, and select **{{label:mesa.showSuggestions}}** to see tags that suit the domain.

## {{label:mesa.fieldControlMode}} {#control-mode}

How agents can change what the profile covers:

- **{{label:mesa.modeAutonomous}}**: use it for what you trust agents to change on their own. If {{label:mesa.fieldPrivacyLevel}} is {{label:mesa.privRestricted}}, MESA treats their actions as {{label:mesa.modeConfirm}}.
- **{{label:mesa.modeConfirm}}**: use it to approve each action yourself. Actions wait for your approval only while MESA is enforced.
- **{{label:mesa.modeReadOnly}}**: blocks changes even while MESA is in {{label:settings.mesaModeAdvisory}} mode. Only {{label:settings.mesaModeOff}} lifts the block.
- **{{label:mesa.modeProhibited}}**: use it for anything agents must leave alone. MESA blocks actions on it while enforced, and in {{label:settings.mesaModeAdvisory}} mode it only warns agents.
- **{{label:mesa.unset}}**: leaves the decision to other profiles or the built-in baseline, and [{{label:workspace.mesaProfiles}}](guide:window.mesaProfiles) shows {{label:mesa.modeInherited}}.

A new entity profile starts at the mode the entity has now. Other new profiles start at {{label:mesa.unset}}.

Setting a mode replaces the built-in baseline, even when it's looser. For example, a lock domain profile set to {{label:mesa.modeConfirm}} makes every lock {{label:mesa.modeConfirm}} instead of {{label:mesa.modeProhibited}}.

Related: [How profiles combine](guide:topic.mesaRules#combining), [The built-in baseline](guide:topic.mesaRules#baseline)

## {{label:mesa.fieldEnforcement}} {#enforcement}

To make one device strict while **{{label:settings.mesaModeLabel}}** in Settings stays {{label:settings.mesaModeAdvisory}}, set this to **{{label:mesa.modeEnforced}}**. While the setting is {{label:settings.mesaModeOff}}, nothing is enforced.

**{{label:mesa.modeAdvisory}}** (default) leaves it to the setting. A broader profile that's {{label:mesa.modeEnforced}} still applies.

Related: [What happens when an action breaks a rule](guide:topic.mesaRules#modes)

## {{label:mesa.fieldTriggersAutomations}} {#triggers-automations}

Whether changing this is likely to start automations. MESA checks your automations against this setting. If you select **{{label:mesa.trigNone}}** but a trigger or condition still uses what the profile covers, a notice appears in [{{label:workspace.advisory}}](guide:window.mesaAdvisory#validation). {{label:mesa.trigUnknown}} by default.

## Describing the effect {#effect}

**{{label:mesa.fieldReversible}}**, **{{label:mesa.fieldReversibilityCost}}**, and **{{label:mesa.fieldSideEffectScope}}** tell agents whether a change can be undone, what undoing it costs, and how far its effect reaches. They inform agents but don't block anything. Each is {{label:mesa.unset}} by default.

## {{label:mesa.fieldPrivacyLevel}} {#privacy-level}

How sensitive the data is that agents get from what the profile covers. {{label:mesa.privNormal}} by default. For highly personal or safety-critical devices, choose **{{label:mesa.privRestricted}}**. MESA treats the actions as {{label:mesa.modeConfirm}}, even under an {{label:mesa.modeAutonomous}} profile.

Related: [Privacy](guide:topic.mesaRules#privacy)

## Saving {#save}

Select **{{label:mesa.save}}** to apply the profile straight away. For an existing profile, **{{label:mesa.save}}** stays unavailable until you change something.

If you've changed something, **{{label:mesa.discardChanges}}** puts the form back as it was saved or suggested. On a profile started from **{{label:mesa.addProfile}}**, it closes the form without saving. Selecting another profile in the list also replaces the form, so you lose unsaved changes.

Saving replaces the whole profile with what the form shows. Fields the form doesn't show, such as declared limits or time windows from an import, are removed. A vendor profile becomes your own.

Related: [What {{label:workspace.profileEditor}} can't set](guide:topic.mesaCoverage#not-in-editor)

### Trigger warnings {#save-warnings}

After you save an entity profile, Phoenix checks your automations against it. Phoenix saves the profile even when it finds a problem, and lists the warnings under the form. Select **{{label:mesa.dismiss}}** to close them.

### {{label:mesa.delete}} {#delete}

Removes the profile after you confirm, and you can't undo it. What it covered then follows its other profiles or the built-in baseline.

Unless you've saved your own profile for an integration, its vendor profile comes back the next time Home Assistant starts.

A suggested profile isn't saved yet, so **{{label:mesa.dismiss}}** appears instead of **{{label:mesa.delete}}**. It hides the [suggestion](guide:window.mesaSuggestions#dismiss) for every administrator and closes the form.

## {{label:mesa.effectiveResolution}} {#effective-resolution}

Shows the values MESA uses for a saved entity profile, with every level combined. Check it when a setting doesn't behave as the profile says. The {{label:mesa.colFrom}} column names the level each value comes from. The {{label:mesa.colOrigin}} column says who wrote it: {{label:mesa.originUser}} means you, and {{label:mesa.originDeveloper}} means an integration's vendor profile.

When a rule doesn't take effect as written, such as an override that MESA ignored, {{label:mesa.resolutionWarnings}} appear. The warnings are in English.

## From Home Assistant's pages {#from-home-assistant}

If you turn on [{{label:settings.injectLabel}}](guide:window.settingsGeneral#inject), you can open this editor from Home Assistant's own pages. It opens as a dialog for the entity, device, area, or integration you're looking at. **{{label:mesa.cancel}}** asks before it discards your changes.
