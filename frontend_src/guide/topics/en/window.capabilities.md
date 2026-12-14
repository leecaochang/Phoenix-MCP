---
{ "id": "window.capabilities", "title": "{{label:accessKeys.cardCapabilities}}", "parent": "workspace.accessKeys", "order": 3, "keywords": ["tools", "permission", "approval", "deny", "allow", "confirm"], "sectionKeywords": { "esphome-write": ["ESPHome", "device file", "rename", "secrets", "Pro"], "core-config": ["time zone", "home location", "units", "country", "Pro"], "debug-read": ["debug logs", "integration logs", "Pro"], "yaml-write": ["edit YAML", "configuration.yaml", "Pro"], "file-write": ["write files", "www", "Pro"], "modes": ["approval", "queue"], "physical-control": ["lock", "alarm", "cover", "valve", "garage door"], "restart": ["reboot"], "backup": ["snapshot"], "camera-read": ["image", "snapshot"], "filesystem": ["www", "themes", "files"], "lovelace-write": ["Lovelace", "dashboard"], "statistics-write": ["statistics", "meter", "Energy spike"], "dashboard-resources": ["custom cards", "JavaScript"], "yaml-edit": ["configuration.yaml", "reload"], "esphome-flash": ["firmware", "OTA"], "registry-write": ["rename entity", "entity ID"], "radio-write": ["Zigbee", "ZHA"], "log-control": ["debug logging"] }, "covers": ["frontend_src/components/CapabilityMatrix.tsx", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/tool_defs.py"] }
---
Capabilities decide which tools the key can use. The [{{label:accessKeys.permissionsTree}}](guide:window.permissions) decides which devices and entities those tools can act on.

Phoenix groups capabilities on tabs by risk, from {{label:caps.tierRead}} to {{label:caps.tierIrreversible}}.

Each capability is {{label:caps.modeDeny}}, {{label:caps.modeAllow}}, or {{label:caps.modeConfirm}}. A key you create with {{label:accessKeys.createAccessKey}} starts with all capabilities set to {{label:caps.modeDeny}}. A key from the setup wizard starts with the persona you select there.

## {{label:caps.modeDeny}}, {{label:caps.modeAllow}}, and {{label:caps.modeConfirm}} {#modes}

- **{{label:caps.modeDeny}}**: the agent can't use these tools. They aren't offered to it, unless {{label:accessKeys.announceAllLabel}} is on.
- **{{label:caps.modeAllow}}**: the agent uses them freely.
- **{{label:caps.modeConfirm}}**: changes wait in [{{label:shell.tabApprovals}}](guide:workspace.approvals) until you decide. Reads covered by the same capability run straight away.

Capabilities under {{label:caps.tierRead}} and {{label:caps.tierEveryday}} can only be {{label:caps.modeDeny}} or {{label:caps.modeAllow}}. Their {{label:caps.modeConfirm}} button is grayed out.

A change applies straight away. If you loosen a capability, the agent carries on, but if you tighten one, Phoenix refuses its requests already in progress. When you approve a request, Phoenix checks the capability again. If it's now {{label:caps.modeDeny}}, the request fails.

Some changes wait for your approval even on {{label:caps.modeAllow}}, such as a dashboard change that adds a custom card.

Related: [What always needs approval](guide:topic.approvalOnAllow), [{{label:accessKeys.inlineWaitLabel}}](guide:window.keySettings#inline-wait), [What pass-through opens](guide:topic.passThrough)

## {{label:caps.tierRead}} {#reads}

### {{label:caps.cap_config_read.label}} {#config-read}

Reads Home Assistant's settings, such as its version and unit system, plus the Energy setup, solar forecasts, and blueprints. The settings leave out exact coordinates, web addresses, and file paths.

The agent can also wait for an entity to change, check how Assist understands a sentence, and test a trigger or condition. All three reach only entities the key can read. Pass-through allows this capability.

{{tools:cap_config_read}}

### {{label:caps.cap_camera_read.label}} {#camera-read}

Takes still images from cameras and image entities the key can reach, such as a vacuum map or a doorbell snapshot. No persona allows it, and pass-through doesn't either.

Actions that use a camera, an image entity, or a camera recording as a media source need it too. One example is a {{label:settings.aiTaskCard}} or {{label:settings.aiImageCard}} task with a picture. So do actions that save a camera picture or clip, or use a private photo, file, or capture library.

{{tools:cap_camera_read}}

### {{label:caps.cap_template_render.label}} {#template-render}

Renders Home Assistant templates, so an agent can calculate a value or try a template before using it. A template reads only entities the key can read, and functions such as `area_entities()` return nothing. Pass-through allows it.

{{tools:cap_template_render}}

### {{label:caps.cap_log_read.label}} {#log-read}

Reads the system log, the logbook, notifications, and integration log levels. Pass-through doesn't allow it.

Phoenix hides entity IDs the key can't read. A message can still name a device or entity in words, such as "Front Door Lock is unavailable".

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

Reads system health, repairs, configuration checks, radio networks, and the ESPHome overview, and validates automations and scripts. With {{label:caps.cap_log_read.label}}, it also reads the fault log, Phoenix's own diagnostics, and the debug records of integrations whose log level the key raised. Pass-through allows it.

Like [log messages](guide:#log-read), repairs and the fault log can name a device or entity the key can't read.

{{tools:cap_diagnostics}}

### {{label:caps.cap_filesystem.label}} {#filesystem}

Reads text files in the www, themes, and custom_templates folders, such as a custom card's code or a theme. Allow it for an agent that works on dashboards or templates. A read returns a file as written, so it can name an entity the key can't see. Pass-through doesn't allow it.

{{tools:cap_filesystem}}

## {{label:caps.tierEveryday}} {#everyday}

### {{label:caps.cap_broadcast.label}} {#broadcast}

Broadcasts a message through Assist satellites, starts conversations on them, and plays announcements and spoken text on speakers. The key also needs {{label:perms.letterGreen}} on the speaker, which is enough for ordinary playback. Pass-through allows it.

{{tools:cap_broadcast}}

### {{label:caps.cap_service_response.label}} {#service-response}

Returns the data an action responds with. Without it, Phoenix refuses actions that only return data, such as weather forecasts and Music Assistant library searches. Other actions still run but return no data. Pass-through allows it.

{{tools:cap_service_response}}

### {{label:caps.cap_esphome_yaml.label}} {#esphome-yaml}

Reads and searches ESPHome device configuration. With the ESPHome Device Builder, it also validates, compiles, and inspects devices. Installing firmware needs [{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash) as well. Pass-through doesn't allow it.

{{tools:cap_esphome_yaml}}

## {{label:caps.tierConfigWrite}} {#config-changes}

Pass-through doesn't allow any of these, so each keeps the mode you set.

### {{label:caps.cap_automation_write.label}} {#automation-write}

Reads, creates, edits, and deletes automations. The [{{label:accessKeys.permissionsTree}}](guide:window.permissions) doesn't limit them, so an automation can act on entities the key can't reach.

[Guardrails](guide:window.guardrails#which-rule) still apply when an agent saves or starts an automation. Phoenix refuses to start one that acts on an entity set to {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}, and refuses a save that adds such an entity. If the entity is set to {{label:rules.modeConfirm}}, the start or the save waits for your approval.

An agent reads an automation as written, so the text can name an entity the key can't see.

Even on {{label:caps.modeAllow}}, [some additions need your approval](guide:topic.approvalOnAllow#automations), such as a blueprint or a call that runs code on the host.

{{tools:cap_automation_write}}

### {{label:caps.cap_script_write.label}} {#script-write}

Reads, creates, edits, and deletes scripts. As with automations, a script can act on entities the key can't reach, and a read returns it as written. The same guardrails apply when an agent saves or starts one, and [some additions need your approval](guide:topic.approvalOnAllow#automations) even on {{label:caps.modeAllow}}.

{{tools:cap_script_write}}

### {{label:caps.cap_blueprint_write.label}} {#blueprint-write}

Creates, edits, and deletes blueprints. To write a blueprint, the key also needs {{label:caps.cap_automation_write.label}} or {{label:caps.cap_script_write.label}}, to match its kind. If that capability or {{label:caps.cap_blueprint_write.label}} is {{label:caps.modeDeny}}, Phoenix refuses the write. If either is {{label:caps.modeConfirm}}, the write waits for your approval.

As with [{{label:caps.cap_automation_write.label}}](guide:#automation-write), [some additions](guide:topic.approvalOnAllow#automations) always need your approval. [Guardrails don't apply](guide:window.guardrails#which-rule) when an agent saves a blueprint, so a blueprint can act on an entity that a guardrail restricts.

Phoenix refuses YAML tags other than `!input` in a blueprint, such as `!include` or `!env_var`, because they read files and environment variables on the host.

{{tools:cap_blueprint_write}}

### {{label:caps.cap_scene_write.label}} {#scene-write}

Reads, creates, edits, and deletes scenes. The key needs {{label:perms.letterGreen}} on every entity in the scene. An entity that no longer exists doesn't count, so an edit can remove it.

{{tools:cap_scene_write}}

### {{label:caps.cap_helper_write.label}} {#helper-write}

Creates, edits, and deletes helpers, such as input helpers, timers, zones, and Template helpers, and changes their settings. The {{label:accessKeys.permissionsTree}} doesn't limit which input, counter, timer, or schedule helpers the agent edits or deletes.

The key needs {{label:perms.letterGreen}} on zones, tags, and people, and on every entity a helper is set to use. Deleting a Template helper also needs {{label:caps.cap_integration_write.label}}, and {{label:perms.letterGreen}} on every entity the helper owns.

{{tools:cap_helper_write}}

### {{label:caps.cap_calendar_write.label}} {#calendar-write}

Creates, changes, and deletes events on calendars where the key has {{label:perms.letterGreen}}, if the calendar's integration supports it. A deleted event can't be restored.

{{tools:cap_calendar_write}}

## {{label:caps.tierSystem}} {#system}

Pass-through doesn't allow any of these, so each keeps the mode you set.

### {{label:caps.cap_physical_control.label}} {#physical-control}

Controls locks, alarm panels, covers, and valves, through their own actions or any other action that reaches them. Raw device commands such as `zwave_js.set_value` always need it, and so do ESPHome actions on a device with one of these.

A switch you turned into a lock, cover, or valve in Home Assistant needs it too. One turned into a light, fan, or siren doesn't.

The key also needs {{label:perms.letterGreen}} on those entities in the {{label:accessKeys.permissionsTree}}. A raw command or an ESPHome action needs {{label:perms.letterGreen}} on everything its device can operate, buttons included. Radio tools that change a Zigbee device's properties, bindings, or groups also need {{label:caps.cap_physical_control.label}}.

Creating or editing a scene that includes a lock, alarm panel, cover, or valve needs this capability too.

{{tools:cap_physical_control}}

### {{label:caps.cap_notify.label}} {#notify}

Sends notifications through its own tool, a notify action, or any other action that sends through a notify entity. A [legacy notify action](guide:topic.approvalOnAllow#notify) other than a phone's always needs your approval, even on {{label:caps.modeAllow}}.

{{tools:cap_notify}}

### {{label:caps.cap_restart.label}} {#restart}

Restarts or stops Home Assistant and installs updates, except ESPHome firmware updates, which need [{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash). [Every update needs your approval](guide:topic.approvalOnAllow#updates), even on {{label:caps.modeAllow}}.

With Pro, this capability also covers reinstalling an integration that the Marketplace installed. Every reinstall needs your approval, even on {{label:caps.modeAllow}}.

{{tools:cap_restart}}

### {{label:caps.cap_log_control.label}} {#log-control}

Changes how much an integration writes to the log, for all of Home Assistant. Detailed logging uses disk space and might record sensitive data.

A change can last until a restart, survive one restart, or stay until someone clears it. A change that lasts until a restart can also have a time limit of 5 to 120 minutes. When the limit ends, Phoenix puts the earlier level back.

This capability also needs {{label:caps.cap_log_read.label}}. No persona allows it.

{{tools:cap_log_control}}

### {{label:caps.cap_integration_write.label}} {#integration-write}

Renames integrations and their subentries, such as an AI agent, and changes their options. It also enables and disables integrations, reloads and removes them, and removes devices.

To change an integration, the key needs {{label:perms.letterGreen}} on everything it owns, and to remove a device, {{label:perms.letterGreen}} on that device. {{label:shell.tabChanges}} can restore a removed Template helper, but no other removal.

{{tools:cap_integration_write}}

### {{label:caps.cap_integration_reconfigure.label}} {#integration-reconfigure}

Reconfigures an integration and fixes its repair issues. It also adds subentries, such as an AI agent, and changes their settings. [Subentry settings and repair fixes](guide:topic.approvalOnAllow#integrations) always need your approval, even on {{label:caps.modeAllow}}.

{{tools:cap_integration_reconfigure}}

### {{label:caps.cap_lovelace_write.label}} {#lovelace-write}

Reads and changes dashboards. Without it, the agent can't read dashboards either.

Cards run with the access of whoever opens the dashboard. So even on {{label:caps.modeAllow}}, [some dashboard changes wait for your approval](guide:topic.approvalOnAllow#dashboards), such as a change that adds a template or a custom card.

Phoenix first tests any new templates in a dashboard change. If a template takes too long or goes over a limit, or the test itself fails, Phoenix refuses the change.

{{tools:cap_lovelace_write}}

### {{label:caps.cap_registry_write.label}} {#registry-write}

Renames and deletes entities, and changes their area, device class, labels, and categories. The agent can change an entity's ID, but not its domain. It also edits devices and manages areas, floors, labels, and categories. Purging an entity's recorded history with `recorder.purge_entities` needs this capability too.

{{tools:cap_registry_write}}

### {{label:caps.cap_radio_write.label}} {#radio-write}

Manages Zigbee, Thread, Matter, and Z-Wave networks and their devices. Scanning the network also needs {{label:caps.cap_diagnostics.label}}. Changing a Zigbee device's properties, bindings, or groups also needs {{label:caps.cap_physical_control.label}}.

{{tools:cap_radio_write}}

### {{label:caps.cap_energy_write.label}} {#energy-write}

Changes the Energy dashboard's grid, solar, battery, gas, and water sources, their prices, and its individual devices. The agent changes one entry at a time, and an entity it adds must be one the key can read. Restore an earlier setup from {{label:shell.tabChanges}}.

{{tools:cap_energy_write}}

### {{label:caps.cap_statistics_write.label}} {#statistics-write}

Repairs Recorder statistics, the data the Energy dashboard and history graphs read. An agent can adjust a sum after a meter is replaced or reset. When Home Assistant reports an issue for a statistic, the agent can also delete it or give it the entity's new unit.

To repair a statistic whose entity no longer exists, the agent needs a pass-through key that isn't limited to Assist-exposed entities. If any guardrail is set to {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}, Phoenix refuses this repair.

Restore any repair from {{label:shell.tabChanges}}. Phoenix keeps a safety copy of a deleted statistic's hourly data for up to 30 days.

{{tools:cap_statistics_write}}

### {{label:caps.cap_esphome_flash.label}} {#esphome-flash}

Installs firmware on ESPHome devices, through the ESPHome Device Builder. It also needs {{label:caps.cap_esphome_yaml.label}}. Only the {{label:personas.esphome.label}} persona allows it, with your approval. `update.install` on an ESPHome device needs this capability too, in place of {{label:caps.cap_restart.label}}.

{{tools:cap_esphome_flash}}

### {{label:caps.cap_yaml_edit.label}} {#yaml-edit}

Reads Home Assistant's YAML configuration files and runs its reload actions. It also adds file and line numbers to configuration checks. A read returns a file as written, with credentials hidden, so it can name an entity the key can't see.

{{tools:cap_yaml_edit}}

### {{label:caps.cap_file_write.label}} {{pro}} {#file-write}

Creates and replaces text files in the www, themes, and custom_templates folders. Anyone can open files in www without signing in, and a script written there runs in any browser that loads it. [{{label:personas.home_admin.label}} and {{label:personas.dashboard_designer.label}}](guide:window.persona#pro) set it to {{label:caps.modeConfirm}}.

Phoenix refuses to change a file in these folders that `configuration.yaml` loads, unless it's a theme. To change such a file, the agent needs {{label:caps.cap_yaml_write.label}}.

Phoenix also refuses a write that adds a tag such as `!secret` to a YAML file. A theme that refers to a secret sends its value to everyone who signs in.

{{tools:cap_file_write}}

### {{label:caps.cap_yaml_write.label}} {{pro}} {#yaml-write}

Rewrites a YAML file, or changes one key in it. The agent also needs {{label:caps.cap_yaml_edit.label}}, because it reads a file before changing it. [{{label:personas.automation_builder.label}}, {{label:personas.power_user.label}}, and {{label:personas.home_admin.label}}](guide:window.persona#pro) set it to {{label:caps.modeConfirm}}.

Phoenix refuses changes to these settings:

- Sign-in and multi-factor settings
- Packages
- The folders that actions can read and write, and media folders
- Extra frontend modules, and a development build of the frontend
- YAML dashboards and their resources
- Under `http:`, the proxy, cross-origin, and IP ban settings
- Customized attributes that Phoenix's checks rely on, such as `entity_id` and `group_entities`

Phoenix also refuses a change it can't check, such as one that adds `!env_var` or puts a YAML tag on a key. A value can still use `!secret`.

A change to an automation, script, or scene also needs the matching capability: {{label:caps.cap_automation_write.label}}, {{label:caps.cap_script_write.label}}, or {{label:caps.cap_scene_write.label}}. An intent script needs {{label:caps.cap_script_write.label}}, and anything else that runs an action, such as a template button, needs {{label:caps.cap_automation_write.label}}. If {{label:caps.cap_yaml_write.label}} or that capability is {{label:caps.modeConfirm}}, the change waits for your approval.

Phoenix applies the same checks as the automation, script, and scene tools. In any other configuration, each entity the change names must exist, and the key needs {{label:perms.letterGreen}} on it. Guardrails apply to those entities too.

Even on {{label:caps.modeAllow}}, [some YAML changes need your approval](guide:topic.approvalOnAllow#yaml), such as a new shell command or a change to the home location.

With this capability, the automation, script, and scene tools can also change entries in files that `configuration.yaml` includes. If {{label:caps.cap_yaml_write.label}} is {{label:caps.modeConfirm}}, each of those changes waits for your approval, even when {{label:caps.cap_automation_write.label}}, {{label:caps.cap_script_write.label}}, or {{label:caps.cap_scene_write.label}} is {{label:caps.modeAllow}}.

Entries in a package stay read-only. The YAML tools can change entries written directly in `configuration.yaml`, but the automation, script, and scene tools can't.

A {{label:settings.healthLabel}} fix that you approve can also change entries in files that `configuration.yaml` includes. It can change the templates of a `template:` entry in `configuration.yaml` itself.

{{tools:cap_yaml_write}}

### {{label:caps.cap_esphome_write.label}} {{pro}} {#esphome-write}

Edits, creates, restores, archives, and renames ESPHome device files through the Device Builder, and stores values in the ESPHome `secrets.yaml`. It also needs {{label:caps.cap_esphome_yaml.label}}, and renaming a device needs {{label:caps.cap_esphome_flash.label}} as well, because it installs firmware. [{{label:personas.esphome.label}} and {{label:personas.home_admin.label}}](guide:window.persona#pro) set it to {{label:caps.modeConfirm}}.

If a change makes the device show a Home Assistant entity, the key must be able to read that entity. If the device controls it, the key needs {{label:perms.letterGreen}} on it, and guardrails apply.

Phoenix refuses a change that adds `!env_var`, or that includes a secrets file, a hidden file, or a file outside the ESPHome folder. Even on {{label:caps.modeAllow}}, [some changes need your approval](guide:topic.approvalOnAllow#esphome), such as adding an external component.

Storing a secret always waits for your approval, whatever the mode, because you type the value when you approve, and the agent never sees it. A replaced value can't be restored.

{{tools:cap_esphome_write}}

### {{label:caps.cap_core_config.label}} {{pro}} {#core-config}

Changes Home Assistant's home location, time zone, country, currency, language, and unit system. Every change needs your approval, so {{label:caps.modeAllow}} isn't available. Only the [{{label:personas.home_admin.label}}](guide:window.persona#pro) persona sets it to {{label:caps.modeConfirm}}.

{{label:workspace.review}} shows you the old and new values. The agent never sees the stored location, but it can still set a new one. Phoenix keeps no earlier version, so {{label:shell.tabChanges}} can't put a change back.

A key with {{label:caps.cap_yaml_write.label}} can change the same settings under `homeassistant:` in `configuration.yaml`, and also the internal and external addresses. Each of these changes always needs your approval too.

{{tools:cap_core_config}}

### {{label:caps.cap_debug_read.label}} {{pro}} {#debug-read}

Reads the records that [{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all) collects while that setting is on. The agent also needs {{label:caps.cap_log_read.label}} and {{label:caps.cap_diagnostics.label}}.

A log read can't wait for your approval, so {{label:caps.modeConfirm}} works like {{label:caps.modeDeny}}. No persona allows it.

{{tools:cap_debug_read}}

## {{label:caps.tierIrreversible}} {#high-risk}

### {{label:caps.cap_backup.label}} {#backup}

Lists backups and creates new ones, with the contents and encryption set in Home Assistant's backup settings. Agents can't restore a backup, so do that in Home Assistant.

{{tools:cap_backup}}

### {{label:caps.cap_dashboard_resources.label}} {#dashboard-resources}

Adds, changes, and removes dashboard resources, the JavaScript and CSS files that dashboards load, including custom cards. Every change needs your approval, so {{label:caps.modeAllow}} isn't available. Files must come from `/local/` or `/hacsfiles/`. Phoenix changes and removes only the resources it added itself.

Every browser that opens a dashboard runs the JavaScript files with that person's Home Assistant access. An administrator's browser also runs the JavaScript modules when it opens the Phoenix MCP panel, because the panel reads the custom cards those modules add.

{{tools:cap_dashboard_resources}}

## Tools that need no capability {#no-capability}

The [{{label:accessKeys.permissionsTree}}](guide:window.permissions) decides which entities these tools reach. Phoenix offers the ones that change something only when the tree gives the key {{label:perms.letterGreen}} on at least one domain, device, or entity. A pass-through key, or one with {{label:accessKeys.announceAllLabel}} on, always gets them.

Some calls still need a capability, such as locking a door, which needs {{label:caps.cap_physical_control.label}}.

{{tools:none}}
