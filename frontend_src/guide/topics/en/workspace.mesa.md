---
{ "id": "workspace.mesa", "title": "MESA Workspace", "order": 40, "keywords": ["MESA", "safety", "profiles", "control mode"], "covers": ["frontend_src/components/MesaIdentity.tsx"] }
---
MESA is Phoenix's device safety layer. A profile tells MESA how to treat an entity, device, area, integration, or domain. For example, it sets whether agents act freely, ask you first, or must leave it alone. MESA applies on top of what each access key allows.

- [{{label:workspace.mesaProfiles}}](guide:window.mesaProfiles): a list of your MESA profiles. Select one to open it, or select **{{label:mesa.addProfile}}** to start a new one. Import and export profiles from the **{{label:mesa.menu}}** menu.
- [{{label:workspace.profileEditor}}](guide:window.mesaEditor): where you change the selected profile and save it.
- [{{label:mesa.suggestTitle}}](guide:window.mesaSuggestions): devices and automations that might need a profile. Nothing changes until you save one.
- [{{label:workspace.advisory}}](guide:window.mesaAdvisory): findings from MESA. The window appears only when it has a finding to show.

Set how strictly MESA acts with **{{label:settings.mesaModeLabel}}** in [Settings](guide:window.settingsSafety#mesa-mode). In {{label:settings.mesaModeAdvisory}} mode, the default, most rules only warn the agent.

Related: [How MESA Decides](guide:topic.mesaRules), [Profile buttons on Home Assistant's pages](guide:window.settingsGeneral#inject)
