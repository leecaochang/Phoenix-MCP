---
{ "id": "window.capabilities", "title": "{{label:accessKeys.cardCapabilities}}", "parent": "workspace.accessKeys", "order": 3, "keywords": ["tools", "permission", "approval", "deny", "allow", "confirm"], "sectionKeywords": { "esphome-write": ["ESPHome", "device file", "rename", "secrets", "Pro"], "core-config": ["time zone", "home location", "units", "country", "Pro"], "debug-read": ["debug logs", "integration logs", "Pro"], "yaml-write": ["edit YAML", "configuration.yaml", "Pro"], "file-write": ["write files", "www", "Pro"], "modes": ["approval", "queue"], "physical-control": ["lock", "alarm", "cover", "valve", "garage door"], "restart": ["reboot"], "backup": ["snapshot"], "camera-read": ["image", "snapshot"], "filesystem": ["www", "themes", "files"], "lovelace-write": ["Lovelace", "dashboard"], "statistics-write": ["statistics", "meter", "Energy spike"], "dashboard-resources": ["custom cards", "JavaScript"], "yaml-edit": ["configuration.yaml", "reload"], "esphome-flash": ["firmware", "OTA"], "registry-write": ["rename entity", "entity ID"], "radio-write": ["Zigbee", "ZHA"], "log-control": ["debug logging"] }, "covers": ["frontend_src/components/CapabilityMatrix.tsx", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/tool_defs.py"] }
---
Capabilities decide which tools the key can use. Each one is {{label:caps.modeDeny}}, {{label:caps.modeAllow}}, or {{label:caps.modeConfirm}}. A new key starts with every capability set to {{label:caps.modeDeny}}.

Capabilities decide what kind of thing the agent can do. The [{{label:accessKeys.permissionsTree}}](guide:window.permissions) decides which devices and entities it can do it to.

## {{label:caps.modeDeny}}, {{label:caps.modeAllow}}, and {{label:caps.modeConfirm}} {#modes}

- **{{label:caps.modeDeny}}**: the agent can't use these tools. They aren't offered to it, unless {{label:accessKeys.announceAllLabel}} is on.
- **{{label:caps.modeAllow}}**: the agent uses them freely.
- **{{label:caps.modeConfirm}}**: changes wait in [{{label:shell.tabApprovals}}](guide:workspace.approvals) until you decide. Reads covered by the same capability run straight away.

Capabilities under {{label:caps.tierRead}} and {{label:caps.tierEveryday}} can only be {{label:caps.modeDeny}} or {{label:caps.modeAllow}}. Their {{label:caps.modeConfirm}} button is grayed out.

A change applies straight away. If you loosen a capability, the agent carries on, but if you tighten one, Phoenix refuses its requests already in progress. When you approve a request, Phoenix checks the capability again. If it's now {{label:caps.modeDeny}}, the request fails.

Related: [{{label:accessKeys.inlineWaitLabel}}](guide:window.keySettings#inline-wait), [What pass-through opens](guide:topic.passThrough)

## {{label:caps.tierRead}} {#reads}

### {{label:caps.cap_config_read.label}} {#config-read}

Reads Home Assistant's settings, such as its version and unit system, plus the Energy setup, solar forecasts, blueprints, and MESA profiles. The settings leave out exact coordinates, web addresses, and file paths.

The agent can also wait for an entity to change, check how Assist understands a sentence, and test a trigger or condition. All three reach only entities the key can read. Pass-through allows this capability.

{{tools:cap_config_read}}

### {{label:caps.cap_camera_read.label}} {#camera-read}

Takes still images from cameras and image entities the key can reach, such as a vacuum map or a doorbell snapshot. No persona allows it, and pass-through doesn't either.

Actions that use a camera, an image entity, or a camera recording as a media source need it too. One example is a picture attached to a {{label:settings.aiTaskCard}} or {{label:settings.aiImageCard}} task. Actions that use a private photo, file, or capture library need it as well.

{{tools:cap_camera_read}}

### {{label:caps.cap_template_render.label}} {#template-render}

Renders Home Assistant templates, so an agent can calculate a value or try a template before using it. A template reads only entities the key can read, and functions such as `area_entities()` return nothing. Pass-through allows it.

{{tools:cap_template_render}}

### {{label:caps.cap_log_read.label}} {#log-read}

Reads the system log, the logbook, notifications, and integration log levels. Pass-through doesn't allow it.

Home Assistant and integrations write these messages. Phoenix hides entity IDs the key can't read. A message can still name a device or entity in words, such as "Front Door Lock is unavailable".

{{tools:cap_log_read}}

### {{label:caps.cap_search.label}} {#search}

Searches and describes entities, areas, relationships, and available actions, including dry runs, within what the key can reach. Every persona allows it, and so does pass-through.

{{tools:cap_search}}

### {{label:caps.cap_registry_read.label}} {#registry-read}

Lists areas, floors, zones, devices, automations, scripts, scenes, helpers, and labels, which is how an agent finds their names and IDs. Every persona allows it, and so does pass-through.

{{tools:cap_registry_read}}

### {{label:caps.cap_traces.label}} {#traces}

Reads the traces of automation and script runs, which an agent needs to find out why one failed or didn't run. It covers only automations and scripts the key can read, and hides the values of any entity the key can't read. Pass-through allows it.

{{tools:cap_traces}}

### {{label:caps.cap_diagnostics.label}} {#diagnostics}

Reads system health, repairs, configuration checks, radio networks, and the ESPHome overview, and validates automations and scripts. With {{label:caps.cap_log_read.label}}, it also reads the fault log, captured debug records, and Phoenix's own diagnostics. Pass-through allows it.

Like [log messages](guide:#log-read), repairs and the fault log can name a device or entity the key can't read.

{{tools:cap_diagnostics}}

### {{label:caps.cap_filesystem.label}} {#filesystem}

Reads text files in the www, themes, and custom_templates folders, such as a custom card's code or a theme. Allow it for an agent that works on dashboards or templates. Pass-through doesn't allow it.

{{tools:cap_filesystem}}

## {{label:caps.tierEveryday}} {#everyday}

### {{label:caps.cap_broadcast.label}} {#broadcast}

Broadcasts a message through Assist satellites, starts conversations on them, and plays announcements and spoken text on speakers. The key also needs {{label:perms.letterGreen}} on the speaker, which is all that ordinary playback needs. Pass-through allows it.

{{tools:cap_broadcast}}

### {{label:caps.cap_service_response.label}} {#service-response}

Returns the data an action responds with. Without it, most actions still run but return no data. Phoenix refuses actions that only return data, such as weather forecasts and Music Assistant library searches. Pass-through allows it.

{{tools:cap_service_response}}

### {{label:caps.cap_esphome_yaml.label}} {#esphome-yaml}

Reads and searches ESPHome device configuration. With the ESPHome Device Builder, it also validates, compiles, and inspects devices. Installing firmware needs [{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash) as well. Pass-through doesn't allow it.

{{tools:cap_esphome_yaml}}

## {{label:caps.tierConfigWrite}} {#config-changes}

Pass-through never changes these. Each keeps its own setting.

### {{label:caps.cap_automation_write.label}} {#automation-write}

Reads, creates, edits, and deletes automations. The [{{label:accessKeys.permissionsTree}}](guide:window.permissions) doesn't limit them, so an automation can act on entities the key can't reach.

Even on {{label:caps.modeAllow}}, a change that adds any of these needs your approval:

- A blueprint
- A templated action name
- A restart or update
- A change to the home location or the default log level
- A camera snapshot, camera recording, or image snapshot saved to a file
- A call that runs code or reaches the host

{{tools:cap_automation_write}}

### {{label:caps.cap_script_write.label}} {#script-write}

Reads, creates, edits, and deletes scripts. As with automations, a script can act on entities the key can't reach, and the same approval rule applies.

{{tools:cap_script_write}}

### {{label:caps.cap_blueprint_write.label}} {#blueprint-write}

Creates, edits, and deletes blueprints. To write a blueprint, the key also needs {{label:caps.cap_automation_write.label}} or {{label:caps.cap_script_write.label}}, to match its kind. If that capability or {{label:caps.cap_blueprint_write.label}} is {{label:caps.modeDeny}}, Phoenix refuses the write. If either is {{label:caps.modeConfirm}}, the write waits for your approval.

As with [{{label:caps.cap_automation_write.label}}](guide:#automation-write), some additions always need your approval. Phoenix refuses YAML tags other than `!input` in a blueprint, such as `!include` or `!env_var`, because they read files and environment variables on the host.

{{tools:cap_blueprint_write}}

### {{label:caps.cap_scene_write.label}} {#scene-write}

Reads, creates, edits, and deletes scenes. The key needs {{label:perms.letterGreen}} on every entity in the scene. An entity that no longer exists doesn't count, so an edit can remove it.

{{tools:cap_scene_write}}

### {{label:caps.cap_helper_write.label}} {#helper-write}

Creates, edits, and deletes helpers, such as input helpers, timers, zones, and Template helpers, and changes their settings. The {{label:accessKeys.permissionsTree}} doesn't limit which input, counter, timer, or schedule helpers the agent edits or deletes.

The key needs {{label:perms.letterGreen}} on zones, tags, and people, and on every entity a helper is set to use. Deleting a Template helper also needs {{label:caps.cap_integration_write.label}}.

{{tools:cap_helper_write}}

### {{label:caps.cap_calendar_write.label}} {#calendar-write}

Creates, changes, and deletes events on calendars the key has {{label:perms.letterGreen}} on, if the calendar's integration supports it. A deleted event can't be restored.

{{tools:cap_calendar_write}}

## {{label:caps.tierSystem}} {#system}

### {{label:caps.cap_physical_control.label}} {#physical-control}

Controls locks, alarm panels, covers, and valves, through their own actions or any other action that reaches them. Raw device commands such as `zwave_js.set_value` always need it, and so do ESPHome actions on a device with one of these.

The key also needs {{label:perms.letterGreen}} on those entities in the {{label:accessKeys.permissionsTree}}. A raw command or an ESPHome action needs {{label:perms.letterGreen}} on everything its device can operate, buttons included. Radio tools that change Zigbee devices also need {{label:caps.cap_physical_control.label}}.

Creating or editing a scene with one of these in it needs this capability as well.

{{tools:cap_physical_control}}

### {{label:caps.cap_notify.label}} {#notify}

Sends notifications, through its own tool, a notify action, or any other action that sends through a notify entity. A legacy notify action other than a phone's always needs your approval, even on {{label:caps.modeAllow}}.

{{tools:cap_notify}}

### {{label:caps.cap_restart.label}} {#restart}

Restarts or stops Home Assistant and installs updates, except ESPHome firmware updates, which need [{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash). Every update needs your approval, even on {{label:caps.modeAllow}}.

The approval request shows the update's release notes, or a link to them, as Home Assistant's install dialog does. With Home Assistant 2026.12 or later, it also shows any steps the integration asks for before installing, such as waking a sleeping battery device.

Beside each release link, the request names the website the link opens. Phoenix shows a link only if it's an ordinary web address, so it leaves out one with a user name in it, for example.

{{tools:cap_restart}}

### {{label:caps.cap_log_control.label}} {#log-control}

Changes how much an integration writes to the log, for all of Home Assistant. Detailed logging uses disk space and might record sensitive data.

A change can last until a restart, survive one restart, or stay until someone clears it. One that lasts until a restart can also have a time limit of 5 to 120 minutes, after which Phoenix puts the earlier level back.

This capability also needs {{label:caps.cap_log_read.label}}. No persona allows it.

{{tools:cap_log_control}}

### {{label:caps.cap_integration_write.label}} {#integration-write}

Renames integrations and their subentries, such as an AI agent, and changes their options. It also turns integrations on and off, reloads and removes them, and removes devices.

The key needs {{label:perms.letterGreen}} on everything an integration owns to change it, and on a device to remove it. Check each removal carefully. {{label:shell.tabChanges}} can restore a removed Template helper, but no other removal.

{{tools:cap_integration_write}}

### {{label:caps.cap_integration_reconfigure.label}} {#integration-reconfigure}

Reconfigures an integration and fixes its repair issues. It also adds subentries, such as an AI agent, and changes their settings. Subentry settings and repair fixes always need your approval, even on {{label:caps.modeAllow}}.

{{tools:cap_integration_reconfigure}}

### {{label:caps.cap_lovelace_write.label}} {#lovelace-write}

Reads and changes dashboards. Without it, the agent can't read dashboards either.

Cards run with the access of whoever opens the dashboard. So even on {{label:caps.modeAllow}}, a change waits for your approval if it does any of these:

- Adds a template
- Adds or changes a custom card
- Adds a picture or link from another site
- Adds a script or data link, except a PNG, JPEG, GIF, or WebP picture stored whole in a card setting

If the agent restores an earlier layout that brings such a card back, that waits too.

Making an administrator-only dashboard visible to everyone also waits for your approval.

A custom card already on the dashboard and left unchanged doesn't count. Built-in cards without any of these follow the mode you set.

Phoenix first tries any new templates in a dashboard change. If one crashes, takes too long, or goes over a limit, Phoenix refuses the change.

{{tools:cap_lovelace_write}}

### {{label:caps.cap_registry_write.label}} {#registry-write}

Renames entities, changes their area, device, labels, and categories, and deletes them. It also edits devices and manages areas, floors, labels, and categories. The agent can also change an entity's ID, but not its domain. Purging an entity's recorded history with `recorder.purge_entities` needs this capability too.

{{tools:cap_registry_write}}

### {{label:caps.cap_radio_write.label}} {#radio-write}

Manages Zigbee, Thread, Matter, and Z-Wave networks and their devices. Scanning the network also needs {{label:caps.cap_diagnostics.label}}. Changing devices, bindings, and groups also needs {{label:caps.cap_physical_control.label}}.

{{tools:cap_radio_write}}

### {{label:caps.cap_energy_write.label}} {#energy-write}

Changes the Energy dashboard's grid, solar, battery, gas, and water sources, their prices, and its individual devices. The agent changes one entry at a time, and an entity it adds must be one the key can read. Restore an earlier setup from {{label:shell.tabChanges}}.

{{tools:cap_energy_write}}

### {{label:caps.cap_statistics_write.label}} {#statistics-write}

Repairs Recorder statistics, the data the Energy dashboard and history graphs read. An agent can adjust a sum after a meter is replaced or reset. When Home Assistant reports an issue for a statistic, the agent can also delete it or give it the entity's new unit.

To repair a statistic whose entity no longer exists, the agent needs a pass-through key.

Restore any repair from {{label:shell.tabChanges}}. Phoenix keeps a deleted statistic's hourly rows as a safety copy for up to 30 days.

{{tools:cap_statistics_write}}

### {{label:caps.cap_esphome_flash.label}} {#esphome-flash}

Installs firmware on ESPHome devices, through the ESPHome Device Builder. It also needs {{label:caps.cap_esphome_yaml.label}}. Only the {{label:personas.esphome.label}} persona allows it, with your approval. `update.install` on an ESPHome device needs this capability too, in place of {{label:caps.cap_restart.label}}.

{{tools:cap_esphome_flash}}

### {{label:caps.cap_yaml_edit.label}} {#yaml-edit}

Reads Home Assistant's YAML configuration files and runs its reload actions. It also adds file and line numbers to configuration checks.

{{tools:cap_yaml_edit}}

### {{label:caps.cap_file_write.label}} {{pro}} {#file-write}
Creates and replaces text files in the www, themes, and custom_templates folders. It's available only in [Phoenix MCP Pro](guide:topic.pro). Files in www open without signing in. A script written there runs in any browser that loads it. [Some personas](guide:window.persona#pro) set it to {{label:caps.modeConfirm}}. Pass-through never allows it.

Phoenix refuses to add a tag such as `!secret` to a YAML file or to any file that `configuration.yaml` loads. A theme that refers to a secret sends its value to everyone who signs in.

{{tools:cap_file_write}}

### {{label:caps.cap_yaml_write.label}} {{pro}} {#yaml-write}
Rewrites a YAML file, or changes one key in it. It's available only in [Phoenix MCP Pro](guide:topic.pro). The agent also needs {{label:caps.cap_yaml_edit.label}}, because it reads a file before changing it. Phoenix refuses changes to the sign-in, HTTP, packages, frontend module, and dashboard resource settings. [Some personas](guide:window.persona#pro) set it to {{label:caps.modeConfirm}}. Pass-through never allows it.

A change to an automation, script, or scene also needs the matching capability: {{label:caps.cap_automation_write.label}}, {{label:caps.cap_script_write.label}}, or {{label:caps.cap_scene_write.label}}. Phoenix applies the same checks as the automation, script, and scene tools. If {{label:caps.cap_yaml_write.label}} or that capability is {{label:caps.modeConfirm}}, the change waits for your approval.

A change that adds an item from the list under [{{label:caps.cap_automation_write.label}}](guide:#automation-write) needs your approval, even on {{label:caps.modeAllow}}. A new or changed shell command, command line, or REST command also needs your approval. It runs commands or sends requests from the Home Assistant host.

With this capability, the automation, script, and scene tools can also change automations, scripts, and scenes in files that `configuration.yaml` includes. If {{label:caps.cap_yaml_write.label}} is {{label:caps.modeConfirm}}, each of those changes waits for your approval, even when {{label:caps.cap_automation_write.label}}, {{label:caps.cap_script_write.label}}, or {{label:caps.cap_scene_write.label}} is {{label:caps.modeAllow}}.

Entries in a package, or written directly in `configuration.yaml`, stay read-only. After you approve, a Health checkup's fixes can also change automations, scripts, and scenes in files that `configuration.yaml` includes.

{{tools:cap_yaml_write}}

### {{label:caps.cap_esphome_write.label}} {{pro}} {#esphome-write}
Edits, creates, restores, archives, and renames ESPHome device files through the Device Builder. It also stores values in the ESPHome `secrets.yaml`. It's available only in [Phoenix MCP Pro](guide:topic.pro). Every tool also needs {{label:caps.cap_esphome_yaml.label}}. Renaming a device needs {{label:caps.cap_esphome_flash.label}} as well, because it installs firmware. [Some personas](guide:window.persona#pro) set it to {{label:caps.modeConfirm}}. Pass-through never allows it.

{{tools:cap_esphome_write}}

### {{label:caps.cap_core_config.label}} {{pro}} {#core-config}
Changes Home Assistant's home location, time zone, country, currency, language, and unit system. It's available only in [Phoenix MCP Pro](guide:topic.pro). Every change needs your approval, so {{label:caps.modeAllow}} isn't available. [Some personas](guide:window.persona#pro) set it to {{label:caps.modeConfirm}}. Pass-through never allows it.

Review shows you the old and new values. The agent never sees the stored location, but it can still set a new one.

{{tools:cap_core_config}}

### {{label:caps.cap_debug_read.label}} {{pro}} {#debug-read}
Lets an agent read the records that [{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all) collects while it's on. It's available only in [Phoenix MCP Pro](guide:topic.pro), and the agent also needs {{label:caps.cap_log_read.label}} and {{label:caps.cap_diagnostics.label}}.

A log read can't wait for your approval, so {{label:caps.modeConfirm}} works like {{label:caps.modeDeny}}. No persona allows it, and neither does pass-through.

{{tools:cap_debug_read}}

## {{label:caps.tierIrreversible}} {#high-risk}

### {{label:caps.cap_backup.label}} {#backup}

Lists backups and creates new ones, with the contents and encryption set in Home Assistant's backup settings. Agents can't restore a backup, so do that in Home Assistant.

{{tools:cap_backup}}

### {{label:caps.cap_dashboard_resources.label}} {#dashboard-resources}

Adds, changes, and removes dashboard resources, the JavaScript and CSS files that dashboards load, including custom cards. Every change needs your approval, so {{label:caps.modeAllow}} isn't available. Files must come from `/local/` or `/hacsfiles/`. Phoenix changes and removes only the resources it added itself.

Every browser that opens a dashboard runs the JavaScript files with that person's Home Assistant access. An administrator's browser also runs the JavaScript modules when it opens the Phoenix MCP panel, because the panel reads the custom cards they add.

{{tools:cap_dashboard_resources}}

## Tools that need no capability {#no-capability}

The [{{label:accessKeys.permissionsTree}}](guide:window.permissions) decides which entities these tools reach. The ones that change something are offered only when the tree gives the key Write somewhere.

Some calls still need a capability, such as locking a door, which needs {{label:caps.cap_physical_control.label}}.

{{tools:none}}
