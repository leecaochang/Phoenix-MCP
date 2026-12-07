---
{ "id": "window.persona", "title": "{{label:accessKeys.cardPersona}}", "parent": "workspace.accessKeys", "order": 2, "keywords": ["role", "preset capabilities", "template"], "sectionKeywords": { "home-companion": ["household", "family"], "esphome": ["firmware"], "maintenance": ["backups"], "pro": ["Pro", "upgrade"] }, "covers": ["frontend_src/components/PersonaPicker.tsx", "frontend_src/personas.ts", "custom_components/phoenix_mcp/personas.py"] }
---
A persona sets all of the key's capabilities at once, to suit a kind of agent. Select one, and your choice applies straight away. To adjust single capabilities, use [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities).

A persona decides which tools the agent can use, not which devices it can reach. That's the [{{label:accessKeys.permissionsTree}}](guide:window.permissions). The one exception is {{label:personas.home_companion.label}}.

Most device control doesn't depend on the persona. With every persona except {{label:personas.home_companion.label}}, the agent can control what you set to {{label:perms.letterGreen}} in the tree.

To control locks, alarm panels, covers, and valves, the agent also needs [{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control). So do raw Z-Wave and ISY commands, and changes to Zigbee groups, bindings, and device properties.

## {{label:personas.read_only.label}} {#read-only}

Finds entities and areas, renders templates, and reads configuration, system logs, the registry, automation traces, and diagnostics. It also gets the data an action returns. It changes no configuration, but it can still control what you set to {{label:perms.letterGreen}} in the tree, except what needs {{label:caps.cap_physical_control.label}}.

## {{label:personas.voice_assistant.label}} {#voice-assistant}

Finds entities and areas, renders templates, and reads configuration and the registry. It also gets the data an action returns, and it can send announcements. Notifications and anything that needs {{label:caps.cap_physical_control.label}} wait for your approval.

## {{label:personas.dashboard_designer.label}} {#dashboard-designer}

Finds entities and areas, renders templates, and manages dashboards. It also reads configuration, the registry, and theme and card files. Changes to the Energy dashboard and to dashboard resources need your approval.

## {{label:personas.maintenance.label}} {#maintenance}

Finds entities and areas, renders templates, and reads configuration, system logs, the registry, automation traces, and diagnostics. It also gets the data an action returns and creates backups. Restarts, entity registry changes, statistics repairs, and radio management need your approval.

## {{label:personas.automation_builder.label}} {#automation-builder}

Reads what {{label:personas.read_only.label}} reads, and manages automations, scripts, blueprints, scenes, helpers, and calendar events. It can also send announcements, but notifications, restarts, and anything that needs {{label:caps.cap_physical_control.label}} wait for your approval.

## {{label:personas.power_user.label}} {#power-user}

Everything {{label:personas.automation_builder.label}} does. With your approval, it also changes integrations, dashboards, the entity registry, the Energy dashboard, and dashboard resources. Restarts, statistics repairs, radio management, and backups need approval too.

## {{label:personas.home_admin.label}} {#home-admin}

Everything {{label:personas.power_user.label}} does. It also reads theme and card files, ESPHome device YAML, and your YAML configuration. Reloading YAML configuration needs your approval. It can't view camera images, change integration log levels, or install ESPHome firmware.

## {{label:personas.new_user.label}} {#new-user}

Finds entities and areas, renders templates, and reads configuration and the registry. It also gets the data an action returns, and anything that needs {{label:caps.cap_physical_control.label}} waits for your approval. The setup wizard starts with this persona.

## {{label:personas.esphome.label}} {#esphome}

Finds entities and areas, and reads configuration, system logs, the registry, diagnostics, and ESPHome device YAML. It also gets the data an action returns. Only this persona can install firmware, and each install needs your approval.

## {{label:personas.home_companion.label}} {#home-companion}

For an assistant that people at home use. The agent gets a single tool that passes requests to a model that Phoenix calls. The persona reaches only household devices, whatever the tree grants. Anything that needs {{label:caps.cap_physical_control.label}} waits for your approval.

It can control lights, fans, switches, toggle helpers, climate, covers, valves, media players, vacuums, humidifiers, and timers.

It can read binary sensors, weather, calendars, and the sun, plus temperature, humidity, light, power, energy, and battery sensors. It can't change those, even with {{label:perms.letterGreen}}. It can't reach anything else, so the tree shows {{label:perms.stateNoAccess}} there.

In {{label:agentchat.title}}, this persona uses the account chosen there. Everywhere else, it uses the account and model of the {{label:settings.voiceCard}}. It can't use {{label:accessKeys.passThroughMode}} or {{label:accessKeys.announceAllLabel}}, so when you select it, Phoenix turns both off and tells you. If you change a capability, the persona stays {{label:personas.home_companion.label}}.

## Personas in Phoenix MCP Pro {{pro}} {#pro}

In [Phoenix MCP Pro](guide:topic.pro), five personas also include Pro capabilities. Each of these capabilities is set to {{label:caps.modeConfirm}}, so changes wait for your approval:

- {{label:personas.home_admin.label}}: {{label:caps.cap_yaml_write.label}}, {{label:caps.cap_file_write.label}}, {{label:caps.cap_esphome_write.label}}, and {{label:caps.cap_core_config.label}}
- {{label:personas.automation_builder.label}} and {{label:personas.power_user.label}}: {{label:caps.cap_yaml_write.label}}
- {{label:personas.dashboard_designer.label}}: {{label:caps.cap_file_write.label}}
- {{label:personas.esphome.label}}: {{label:caps.cap_esphome_write.label}}

After you switch to Pro and Home Assistant restarts, keys that use one of these personas get the persona's Pro capabilities. A {{label:personas.custom.label}} key keeps its settings.

No persona includes {{label:caps.cap_debug_read.label}}.

## {{label:personas.custom.label}} {#custom}

Any mix of capabilities. If you change a single capability, the persona becomes {{label:personas.custom.label}}, or the persona whose settings now match.

If the key was {{label:personas.custom.label}} when you switched away and you haven't reloaded the page, selecting {{label:personas.custom.label}} again brings back its earlier custom settings.
