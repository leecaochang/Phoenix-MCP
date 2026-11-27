---
{ "id": "window.persona", "title": "{{label:accessKeys.cardPersona}}", "parent": "workspace.accessKeys", "order": 2, "keywords": ["role", "preset capabilities", "template"], "sectionKeywords": { "home-companion": ["household", "family"], "esphome": ["firmware"], "maintenance": ["backups"] }, "covers": ["frontend_src/components/PersonaPicker.tsx", "frontend_src/personas.ts", "custom_components/phoenix_mcp/personas.py"] }
---
A persona sets all of the key's capabilities at once, to suit a kind of agent. Select one. If you need to, adjust single capabilities in [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities). Your choice applies straight away.

A persona decides which tools the agent can use, not which devices it can reach. That's the [{{label:accessKeys.permissionsTree}}](guide:window.permissions). The one exception is {{label:personas.home_companion.label}}.

Personas don't stop an agent from controlling devices. With every persona except {{label:personas.home_companion.label}}, the agent can control anything you set to W in the tree. Only locks, alarm panels, covers, and valves also need [{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control).

With any [{{label:settings.colorThemeLabel}}](guide:window.settingsGeneral#color-theme) except {{label:settings.colorTheme.spartan}}, three personas have their own color: {{label:personas.home_companion.label}} gold, {{label:personas.new_user.label}} green, and {{label:personas.custom.label}} blue.

## {{label:personas.read_only.label}} {#read-only}

Finds entities and areas, renders templates, and reads configuration, system logs, the registry, automation traces, and diagnostics. It also gets the data an action returns. It changes no configuration, but it can still control anything set to W in the tree.

## {{label:personas.voice_assistant.label}} {#voice-assistant}

Finds entities and areas, renders templates, and reads configuration and the registry. It also gets the data an action returns and can broadcast. Notifications and physical control need your approval.

## {{label:personas.dashboard_designer.label}} {#dashboard-designer}

Reads configuration, templates, search, the registry, and theme and card files, and manages dashboards. Changes to the Energy dashboard and to dashboard resources need your approval.

## {{label:personas.maintenance.label}} {#maintenance}

Finds entities and areas, renders templates, and reads configuration, system logs, the registry, automation traces, and diagnostics. It also gets the data an action returns and creates backups. Restarts, entity registry changes, statistics repairs, and radio management need your approval.

## {{label:personas.automation_builder.label}} {#automation-builder}

All the usual reads, and manages automations, scripts, blueprints, scenes, helpers, and calendar events. It can also broadcast. Notifications, physical control, and restarts need your approval.

## {{label:personas.power_user.label}} {#power-user}

Everything {{label:personas.automation_builder.label}} does, and restarts without asking. Changes to integrations, dashboards, the entity registry, the Energy dashboard, and dashboard resources need your approval. So do statistics repairs, radio management, and backups.

## {{label:personas.home_admin.label}} {#home-admin}

Everything {{label:personas.power_user.label}} does, plus reading theme and card files and ESPHome device YAML. Restarts and YAML configuration need your approval too. It doesn't allow camera images, integration log levels, or ESPHome firmware flashing.

## {{label:personas.new_user.label}} {#new-user}

Finds entities and areas, renders templates, and reads configuration and the registry. It also gets the data an action returns. Physical control needs your approval. The setup wizard starts with this persona.

## {{label:personas.esphome.label}} {#esphome}

Finds entities and areas, and reads configuration, system logs, the registry, diagnostics, and ESPHome device YAML. It also gets the data an action returns. Flashing firmware needs your approval. This is the only persona that allows it.

## {{label:personas.home_companion.label}} {#home-companion}

For a household helper. The agent gets a single tool that passes requests to Phoenix's own model. It reaches only household devices, whatever the tree grants. Physical control needs your approval.

It can control lights, fans, switches, toggle helpers, climate, covers, valves, media players, vacuums, humidifiers, and timers.

It can read binary sensors, weather, calendars, and the sun, plus temperature, humidity, light, power, energy, and battery sensors. It can't change those, even with W. It can't reach anything else, so the tree shows {{label:perms.stateNoAccess}} there.

In Agent Chat, it uses the account chosen there. Everywhere else, it uses the Voice Agent's account and model. It can't use pass-through or announce all tools. Selecting it turns both off, and Phoenix tells you when it does. Changing a capability doesn't turn it into {{label:personas.custom.label}}.

## {{label:personas.custom.label}} {#custom}

Any mix of capabilities. If you change a single capability, the persona becomes {{label:personas.custom.label}}, or the persona whose settings now match.

If the key was {{label:personas.custom.label}} when you switched away and you haven't reloaded the page, selecting {{label:personas.custom.label}} again brings back its earlier custom settings.
