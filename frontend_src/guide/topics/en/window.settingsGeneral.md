---
{ "id": "window.settingsGeneral", "title": "{{label:workspace.general}}", "parent": "workspace.settings", "order": 7, "sectionKeywords": { "hide-empty-my": ["toolbar", "My Workspace", "empty"], "language": ["translation", "locale"], "theme": ["dark mode", "light mode"], "color-theme": ["colors", "palette", "appearance", "Spartan", "Wayfinding", "Framed", "Mist", "Office", "Aubergine", "Autumn"], "presets": ["presets"], "inject": ["guardrail buttons", "diamond", "star"], "about": ["version", "edition", "Pro"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/i18n/index.ts", "frontend_src/inject/index.ts", "frontend_src/inject/RulePopover.tsx", "frontend_src/ui/theme.ts", "frontend_src/themes.css", "custom_components/phoenix_mcp/edition.py", "custom_components/phoenix_mcp/edition_active.py", "frontend_src/edition/active.ts"] }
---
Choose the panel's language and theme, enable or disable optional features, and see which version you have.

## {{label:settings.languageLabel}} {#language}

The panel's language. **{{label:settings.languageAuto}}** uses your Home Assistant profile's language, or English if Phoenix doesn't have it. Each language is listed in its own name.

This choice applies to this browser only and changes the panel and {{label:agentchat.title}} straight away.

## {{label:settings.themeLabel}} {#theme}

Switches the panel, the Guide, and {{label:agentchat.title}} between light and dark. Choose {{label:settings.themeLight}}, {{label:settings.themeDark}}, or {{label:settings.themeAuto}} (default), which follows Home Assistant's dark mode. This choice applies to this browser only.

## {{label:settings.colorThemeLabel}} {#color-theme}

Changes the colors of the whole panel, the Guide, and {{label:agentchat.title}} straight away. Each color theme has a light and a dark version, and {{label:settings.themeLabel}} picks which one you see. The choice applies to this browser only.

- **{{label:settings.colorTheme.aubergine}}**: a deep plum toolbar band with plum buttons, like a popular team chat app.
- **{{label:settings.colorTheme.autumn}}**: a rust-brown toolbar band over warm paper, with tan window title bars and burnt-orange buttons.
- **{{label:settings.colorTheme.framed}}**: windows get a colored frame and title bar, and the window you're working in has the stronger frame.
- **{{label:settings.colorTheme.mist}}**: soft blue throughout, with blue buttons and selection.
- **{{label:settings.colorTheme.office}}**: a blue toolbar band and white windows, like a desktop office suite.
- **{{label:settings.colorTheme.spartan}}** (default): black and white, with color only where it means something.
- **{{label:settings.colorTheme.wayfinding}}**: like {{label:settings.colorTheme.spartan}}, but each workspace has its own color on its toolbar button, on its tools, and on the icons in its windows.

Status colors keep their meaning in every theme: green for allowed, red for denied, amber for waiting on you. In {{label:settings.colorTheme.mist}} and {{label:settings.colorTheme.office}}, {{label:perms.levelRead}} access shows in violet, because blue is already their button color.

Every theme except {{label:settings.colorTheme.spartan}} also colors three personas: {{label:personas.home_companion.label}} gold, {{label:personas.new_user.label}} green, and {{label:personas.custom.label}} blue.

## {{label:settings.presetsLabel}} {#presets}

A preset saves an access key's whole setup, so you can switch the key between setups. Enabling presets gives every key a starting preset, and shows the {{label:accessKeys.cardPresets}} window in {{label:shell.tabAccessKeys}}. Off by default.

Each key can hold up to eight presets. Disabling presets hides them, but doesn't delete them.

Related: [Access Keys](guide:workspace.accessKeys)

## {{label:settings.injectLabel}} {#inject}

Adds guardrail buttons to Home Assistant's own pages: the entity, automation, script, scene, helper, and people lists, and the device, area, and integration pages. Only administrators see them. Off by default.

The button is a four-pointed star, like the Phoenix icon in the sidebar. It's an outline when the item has no guardrail of its own, and filled in the guardrail's color when it has one.

Select it to open a small window with the five guardrails. For an entity or a device, a line in the window says what {{label:rules.modeInherit}} would apply.

A change takes effect the next time the page fully loads. If the buttons fail on a page, they stay disabled until the page reloads, but the setting stays on.

Related: [{{label:workspace.guardrails}}](guide:window.guardrails)

## {{label:settings.hideEmptyMyLabel}} {#hide-empty-my}

Takes the **{{label:workspace.myWorkspace}}** button off the toolbar until you add a window to it. Add one with **{{label:workspace.addToMy}}** in a window's menu to bring it back. The button stays while {{label:workspace.myWorkspace}} is on screen. Each person who uses the panel has their own {{label:workspace.myWorkspace}}. Off by default.

## {{label:settings.about}} {#about}

Shows your edition, the Phoenix version, the panel's build, and the oldest Home Assistant version Phoenix supports. Select the edition's name to open its repository. The Marketplace edition also links to Phoenix MCP Pro.

Phoenix MCP comes in two editions: the Marketplace edition and [Phoenix MCP Pro](guide:topic.pro). Pro adds tools the Marketplace edition doesn't allow, such as writing files and changing YAML configuration. To install Pro, use **Add from link** in the Marketplace and enter Pro's GitHub link. [Switching to Pro](guide:topic.pro#switch) has the steps.
