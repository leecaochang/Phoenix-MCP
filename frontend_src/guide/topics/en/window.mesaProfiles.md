---
{ "id": "window.mesaProfiles", "title": "{{label:workspace.mesaProfiles}}", "parent": "workspace.mesa", "order": 1, "keywords": ["MESA", "profile list"], "sectionKeywords": { "add": ["new profile", "create"], "filters": ["search", "type", "control mode", "enforcement", "inherited"], "list": ["columns", "vendor", "source", "tags"], "delete": ["remove"], "actions": ["rescan", "restore dismissed"], "import": ["archive", "backup", "replace", "upload"], "export": ["archive", "backup", "download"] }, "covers": ["frontend_src/views/MesaWindows.tsx", "frontend_src/views/MesaView.tsx", "frontend_src/shell/mesa.tsx", "custom_components/phoenix_mcp/admin/mesa.py", "custom_components/phoenix_mcp/mesa_core/portability.py"] }
---
This window lists every MESA profile, whatever it covers. The list updates by itself.

## {{label:mesa.addProfile}} {#add}

Starts a new profile in [{{label:workspace.profileEditor}}](guide:window.mesaEditor). Select what it covers: an entity, a device, an area, an integration, or a domain. Nothing is saved until you select **{{label:mesa.save}}** there.

Related: [Levels](guide:topic.mesaRules#levels)

## {{label:logs.filters}} {#filters}

Narrows the list by **{{label:mesa.colAppliesTo}}**, **{{label:mesa.colControl}}**, and **{{label:mesa.fieldEnforcement}}**. Each choice shows how many profiles it matches. **{{label:mesa.modeInherited}}** means the profile leaves control mode unset.

Search matches the ID, name, type, and tags, and keeps working while the filters are hidden. Hiding the filters stops them applying until you show them again. Changing a filter closes the open profile.

## The list {#list}

Select a profile to open it in [{{label:workspace.profileEditor}}](guide:window.mesaEditor). When the profile is enforced, {{label:mesa.modeEnforced}} shows beside its control mode.

**{{label:mesa.colTags}}** and **{{label:mesa.colSource}}** are hidden at first. Show them from a column's menu. The {{label:mesa.colSource}} column says {{label:mesa.vendorBadge}} for a profile that an integration supplies with its code.

## {{label:mesa.delete}} {#delete}

Removes a profile after you select **{{label:mesa.delete}}**, then **{{label:common.confirm}}**. To back out, select **{{label:common.cancel}}** or anywhere else. What it covered then follows its other profiles. If none is left, it follows the built-in baseline.

Unless you've saved your own profile for an integration, its vendor profile comes back the next time Home Assistant starts.

## {{label:mesa.menu}} {#actions}

The menu holds:

- [{{label:mesa.importTitle}}](guide:#import) and [{{label:mesa.exportTitle}}](guide:#export)
- **{{label:mesa.suggestTitle}}**, which shows or hides that window
- **{{label:mesa.rescan}}**, which looks for new [suggestions](guide:window.mesaSuggestions) and {{label:workspace.advisory}} findings straight away
- **{{label:mesa.restoreDismissed}}**, which brings back every dismissed suggestion for every administrator
- **{{label:mesa.restoreNotices}}**, which brings back the findings you dismissed in [{{label:workspace.advisory}}](guide:window.mesaAdvisory), in this browser only

## {{label:mesa.importTitle}} {#import}

Adds profiles from a MESA archive file, such as one you exported. Select **{{label:mesa.browse}}** and select the file. Phoenix shows what the archive contains before you import.

By default, importing keeps the profiles you already have. Turn on **{{label:mesa.replaceExisting}}** to overwrite them instead. The button then reads **{{label:mesa.importAndReplace}}**, and it imports without asking again.

Imported profiles take effect straight away, and Phoenix lists any it refuses. If a profile covers something your home doesn't have, it shows up in [{{label:workspace.advisory}}](guide:window.mesaAdvisory#orphans).

An archive can also hold deployment defaults and fields {{label:workspace.profileEditor}} can't set, such as declared limits and time windows.

Related: [What {{label:workspace.profileEditor}} can't set](guide:topic.mesaRules#not-in-editor)

## {{label:mesa.exportTitle}} {#export}

Downloads every profile, and any deployment defaults, as one archive file to back up or import later. Select **{{label:mesa.export}}** to confirm. Keep the file somewhere safe, because it holds your whole agent safety policy, including profile notes.
