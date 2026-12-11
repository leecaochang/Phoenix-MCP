---
{ "id": "window.presets", "title": "{{label:accessKeys.cardPresets}}", "parent": "workspace.accessKeys", "order": 7, "keywords": ["snapshot", "profile", "switch setup"], "covers": ["frontend_src/views/AccessKeyDetail.tsx"] }
---
A preset is a saved setup for this key. Switch presets to change the key quickly, for example from a careful everyday setup to a broader one for maintenance. To show this window, select **{{label:settings.presetsLabel}}** in [{{label:workspace.general}}](guide:window.settingsGeneral#presets).

A preset holds the key's persona, capabilities, permissions tree, pass-through, Assist exposure, tool announcement, approval wait, and rate limits. It doesn't hold the key's name or guidance.

Each key can have up to eight presets. The preset in use shows {{label:accessKeys.presetActive}}, and {{label:accessKeys.presetModified}} means the key has changed since that preset was last saved.

## {{label:accessKeys.presetSwitchTo}} {#switch-to}

Applies the selected preset once you confirm. Phoenix first shows you what changes, and if the preset enables pass-through, you confirm that too.

Before it switches, Phoenix saves the key's current settings into the active preset. If you don't want to keep your changes in that preset, select **{{label:accessKeys.presetRevertToSaved}}** before you switch.

Switching tells connected agents that the key's settings changed, and resets the key's rate limit count.

## {{label:accessKeys.presetRevertToSaved}} {#revert}

Discards the changes made since the active preset was saved. Phoenix asks you to confirm first. Use it before **{{label:accessKeys.presetSwitchTo}}** to keep those changes out of the active preset.

## {{label:accessKeys.presetSaveCurrent}} {#save-current}

Saves the key's current settings as a new preset and makes it the active one. First, enter a name of up to 40 characters. The preset you were on keeps its last saved state.

## Renaming and deleting {#rename-delete}

Edit a preset's name in place, up to 40 characters. Press Enter to save or Esc to cancel. **{{label:accessKeys.delete}}** removes a preset after you confirm. You can't delete the active preset.
