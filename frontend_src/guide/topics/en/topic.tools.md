---
{"id": "topic.tools", "title": "What Agents Can Do", "parent": "topic.about", "order": 30, "keywords": ["tools", "tool list", "MCP tools", "what can an agent do", "tools/list"], "sectionKeywords": {"rules": ["deny", "hidden tool", "announce all tools", "result size"], "reading": ["get_state", "get_history", "get_statistics", "search_statistics", "get_entity_image", "get_calendar_events", "get_todo_items", "GetLiveContext", "GetDateTime", "history", "statistics", "camera"], "controlling": ["HassTurnOn", "HassTurnOff", "HassLightSet", "HassFanSetSpeed", "HassClimateSetTemperature", "HassSetPosition", "HassStopMoving", "HassMediaPause", "HassMediaSearchAndPlay", "HassSetVolume", "HassVacuumStart", "HassCancelAllTimers", "HassBroadcast", "native tools", "lock", "cover", "HassMediaNext", "HassMediaPrevious", "HassMediaUnpause", "HassMediaPlayerMute", "HassMediaPlayerUnmute", "HassSetVolumeRelative", "HassVacuumCleanArea", "HassVacuumReturnToBase"], "actions": ["call_service", "dry_run_service", "service", "action", "reload", "restart", "response data", "attachments", "media-source"], "lists": ["set_todo_item", "create_calendar_event", "update_calendar_event", "delete_calendar_event", "get_calendar_write", "to-do", "calendar"], "waiting": ["watch_entity", "wait for state"], "testing": ["test_trigger", "test_condition", "test automation", "trigger", "condition"], "home-companion": ["home_request", "household request"], "automations": ["list_automations", "get_automation", "create_automation", "edit_automation", "delete_automation", "list_scripts", "get_script", "create_script", "edit_script", "delete_script", "create_blueprint", "edit_blueprint", "delete_blueprint", "blueprint", "indirect control", "package", "packages"], "scenes": ["list_scenes", "get_scene", "create_scene", "edit_scene", "delete_scene"], "helpers": ["list_helpers", "create_helper", "edit_helper", "delete_helper", "get_helper_settings", "set_helper_settings", "input_boolean", "counter", "timer", "zone", "Template helper"], "dashboards": ["list_dashboards", "create_dashboard", "edit_dashboard", "delete_dashboard", "get_dashboard_config", "set_dashboard_config", "add_dashboard_card", "edit_dashboard_card", "delete_dashboard_card", "patch_dashboard", "list_dashboard_cards", "list_dashboard_resources", "set_dashboard_resource", "Lovelace", "custom cards"], "restore": ["restore_configuration", "undo", "roll back"], "guardrails": ["guardrail", "rule", "rule_note", "confirm", "read-only", "hide"], "configuration": ["get_config", "get_energy_config", "get_solar_forecast", "edit_energy_config", "list_blueprints", "get_blueprint", "render_template", "get_logs", "get_log_detail", "get_logbook", "get_notifications", "list_integration_log_levels", "set_integration_log_level", "template", "logbook", "debug logging"], "diagnostics": ["search_entities", "get_overview", "describe_area", "describe_entity", "find_available_actions", "get_relationships", "whatif", "compare_states", "compare_entities", "recent_activity", "recognize_intent", "list_areas", "list_floors", "list_zones", "list_devices", "get_device", "list_labels", "get_automation_traces", "check_ha_config", "validate_automation_or_script", "get_system_health", "get_repairs", "get_radio_network", "get_esphome_overview", "get_phoenix_diagnostics", "traces"], "files": ["write_file", "set_yaml_config", "patch_yaml_config", "list_files", "read_file", "get_yaml_config", "www", "themes", "custom_templates", "secrets.yaml"], "esphome": ["set_esphome_yaml", "delete_esphome_yaml", "rename_esphome_device", "add_esphome_component", "set_esphome_automation", "delete_esphome_automation", "create_esphome_device", "restore_esphome_version", "set_esphome_secret", "get_esphome_yaml", "search_esphome_yaml", "validate_esphome_yaml", "compile_esphome_firmware", "install_esphome_firmware", "get_esphome_device_logs", "analyze_esphome_memory", "Device Builder", "firmware", "list_esphome_devices", "get_esphome_board", "get_esphome_component", "get_esphome_automations", "get_esphome_history", "check_esphome_connectivity", "clean_esphome_build", "decode_esphome_backtrace", "list_esphome_jobs", "get_esphome_job", "wait_for_esphome_job", "cancel_esphome_job"], "system": ["list_integrations", "set_integration", "set_integration_enabled", "reload_integration", "remove_integration", "reconfigure_integration", "remove_device", "set_entity", "delete_entity", "set_device", "set_area_or_floor", "set_label_or_category", "repair_statistic", "statistics", "list_backups", "create_backup", "restart_ha", "send_notification", "Zigbee", "ZHA", "backup", "rename", "get_radio_device", "scan_radio_network", "permit_zigbee_join", "reinterview_radio_device", "rebuild_zwave_routes", "remove_zwave_failed_node", "Z-Wave", "remove_zigbee_device", "configure_zigbee_reporting", "set_zigbee_device_options", "set_zigbee_device_property", "set_zigbee_binding", "get_zigbee_groups", "create_zigbee_group", "set_zigbee_group_members", "remove_zigbee_group", "set_thread_preferred_network", "Thread", "Matter", "enable_zigbee_availability", "availability", "fix_repair", "set_integration_subentry", "subentry", "repair fix", "set_core_config", "time zone", "home location", "unit system", "reinstall_integration", "reinstall"], "introspection": ["get_approval_status", "wait_for_approval", "get_capability_summary", "get_audit_summary"], "household": ["family member", "non-admin", "voice", "Assist", "AI Task", "data generation", "household"]}, "covers": ["custom_components/phoenix_mcp/automation_refs.py", "custom_components/phoenix_mcp/tool_defs.py", "custom_components/phoenix_mcp/tool_catalog.py", "custom_components/phoenix_mcp/tool_dispatch.py", "custom_components/phoenix_mcp/tool_registration.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/log_read.py", "custom_components/phoenix_mcp/template_sandbox.py", "custom_components/phoenix_mcp/home_companion.py", "custom_components/phoenix_mcp/home_companion_turn.py", "custom_components/phoenix_mcp/household_authority.py", "custom_components/phoenix_mcp/tools/", "custom_components/phoenix_mcp/authoring_validation.py", "custom_components/phoenix_mcp/card_catalog.py", "custom_components/phoenix_mcp/esphome_builder.py", "custom_components/phoenix_mcp/esphome_yaml.py", "custom_components/phoenix_mcp/blueprint_inputs.py", "custom_components/phoenix_mcp/history_summary.py", "custom_components/phoenix_mcp/proxy_diagnostics.py", "custom_components/phoenix_mcp/radio.py", "custom_components/phoenix_mcp/radio_entry.py", "custom_components/phoenix_mcp/matter_radio.py", "custom_components/phoenix_mcp/zwave_radio.py", "custom_components/phoenix_mcp/repair_text.py", "custom_components/phoenix_mcp/recorder_queries.py", "custom_components/phoenix_mcp/service_targets.py", "custom_components/phoenix_mcp/system_log_payload.py", "custom_components/phoenix_mcp/template_diagnostics.py", "custom_components/phoenix_mcp/template_render.py", "custom_components/phoenix_mcp/template_scope.py", "custom_components/phoenix_mcp/template_worker.py", "custom_components/phoenix_mcp/tool_contracts.py", "custom_components/phoenix_mcp/routing/tool_routing.py", "custom_components/phoenix_mcp/yaml_includes.py", "custom_components/phoenix_mcp/logger_control.py", "custom_components/phoenix_mcp/home_companion_response.py", "custom_components/phoenix_mcp/debug_capture.py", "custom_components/phoenix_mcp/fault_log.py", "frontend_src/utils/card_harvest.ts", "frontend_src/utils/dashboard_page.ts", "custom_components/phoenix_mcp/esphome_constants.py", "custom_components/phoenix_mcp/template_limits.py", "custom_components/phoenix_mcp/tool_reference_data.py", "frontend_src/guide/reference.ts", "frontend_src/guide/tool_reference.json"]}
---
An agent works through tools. The [Tool Reference](guide:topic.toolReference) lists every tool with its parameters and an example call.

Two settings on each key limit what an agent can do. [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities) decide what kind of thing it can do, and the [{{label:accessKeys.permissionsTree}}](guide:window.permissions) decides which entities it can do it to.

## How capabilities apply {#rules}

- If a tool's capability is {{label:caps.modeDeny}}, Phoenix doesn't offer it to the agent. Phoenix refuses a call to it before it runs.
- **{{label:accessKeys.announceAllLabel}}** lists every tool anyway, for troubleshooting. The agent still can't use the hidden ones.
- {{label:caps.modeConfirm}} holds a change for your approval. Reads that use the same capability run straight away.
- A result that lists many entities stops at about 64 KB.

Pass-through allows most read capabilities without setting them. Every capability that changes something keeps its own setting.

Related: [Deny, Allow, and Confirm](guide:window.capabilities#modes), [What pass-through opens](guide:topic.passThrough)

## Reading the home {#reading}

Agents read current states, history, statistics, calendars, to-do lists, and a summary of the whole home. They see only the entities the tree lets them read. Phoenix always removes sensitive attributes.

Most reads need no capability, so the tree alone decides what an agent can read. Images from cameras and image entities need {{label:caps.cap_camera_read.label}}. Searching for statistics needs {{label:caps.cap_search.label}}, and so does using a search filter to pick the entities for history or statistics.

- History and statistics come in pages of up to 1,000 rows. Agents get state changes and statistics as a compact table in your home's time zone. Times are to the second, and statistics keep at least four significant digits.
- Some statistics, such as the energy use and cost that a utility's integration imports, belong to no entity. If the tree lets an agent read the integration that imports these statistics, the agent can read them.
- A calendar read covers up to 31 days and 500 events.
- An agent can ask for a camera image of up to 2048 pixels on a side, or leave out the size to get the camera's own.
- Images from image entities always keep their own size. Phoenix refuses any image over 4 MiB.
- A summary of an attribute's values covers at most 7 days.

Allowed by: [{{label:caps.cap_camera_read.label}}](guide:window.capabilities#camera-read), [{{label:caps.cap_search.label}}](guide:window.capabilities#search)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-reading)

## Controlling devices {#controlling}

Agents turn things on and off, set lights, fans, climate, covers, and volume, control media and vacuums, and cancel timers. These are the same commands Assist uses. Every target needs {{label:perms.levelWrite}} in the tree.

Assist and the {{label:settings.voiceCard}} tell Phoenix which device, such as a voice satellite, heard the request. An external app can name its device too.

If the key can read that device, Phoenix uses its area. When two entities share a name, a command that uses that name acts on the entity in the device's area. Phoenix also tells the agent the area.

Related: [Agent Endpoints](guide:topic.agentEndpoints#device)

Controlling locks, alarms, covers, and valves also needs {{label:caps.cap_physical_control.label}}. So does any other action that reaches one, such as an integration's own unlock action. A raw device command such as `zwave_js.set_value` needs it too, whichever entity it names.

On {{label:caps.modeConfirm}}, a command that includes any of these devices waits for your approval. On {{label:caps.modeDeny}}, the agent can't control them.

A raw Z-Wave or ISY command works on the whole device. The agent needs {{label:perms.levelWrite}} on everything the device can operate, such as its locks, lights, and switches. Guardrails check every entity of the device. Phoenix refuses a Z-Wave multicast with `broadcast` on, because it reaches every device on the network.

Announcing a message through Assist satellites, or starting a conversation on one, needs {{label:caps.cap_broadcast.label}}. Guardrails also check every command.

Allowed by: [{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control), [{{label:caps.cap_broadcast.label}}](guide:window.capabilities#broadcast)

Related: [Which guardrail applies](guide:window.guardrails#which-rule)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-controlling)

## Running any action {#actions}

Agents can also run Home Assistant actions on targets they have {{label:perms.levelWrite}} on, and preview the result first. The target must match the action, so Phoenix refuses `light.turn_on` on a switch. `homeassistant.turn_on`, `turn_off`, `toggle`, and `update_entity` work on an entity of any domain. A few actions need more:

- Restarting or stopping Home Assistant needs {{label:caps.cap_restart.label}}, and so does installing any update except an ESPHome one. You must approve every update before Phoenix installs it.
- Reloading automations, scripts, scenes, helpers, or the core configuration needs {{label:caps.cap_yaml_edit.label}}. Guardrails don't check these reloads, or restarting or stopping Home Assistant.
- To get the data an action returns, the agent needs {{label:caps.cap_service_response.label}}. Without it, most actions still run but return no data. Phoenix refuses actions that only return data, such as `weather.get_forecasts`.
- Notify actions, which send messages, need {{label:caps.cap_notify.label}}. So does an integration's own action that sends through a notify entity. A legacy notify action runs only through `send_notification`. Every legacy notify action except a phone's needs your approval.
- Announcements need {{label:caps.cap_broadcast.label}}: `assist_satellite.announce`, `start_conversation`, `ask_question`, `music_assistant.play_announcement`, `media_player.play_media` with `announce`, and `tts.speak`. `tts.speak` also needs {{label:perms.levelWrite}} on every speaker it names.
- Playback other than an announcement needs only {{label:perms.levelWrite}}. Playing a [web address outside your home](guide:topic.approvalOnAllow#web-addresses) always waits for your approval.
- A camera or image named in an action's data as `media-source://camera/<entity_id>` or `media-source://image/<entity_id>` needs {{label:caps.cap_camera_read.label}} and {{label:perms.levelRead}} on it, like any image read.
- Actions that save a camera picture or clip, such as `camera.snapshot` or `blink.save_video`, need {{label:caps.cap_camera_read.label}}, like any image read.
- Phoenix refuses an action that would save a file in `www`, because anyone who can reach Home Assistant can open files there. It also refuses one that would replace an existing file.
- An action that reads a file, such as `telegram_bot.send_photo`, can use only files in the folders Home Assistant allows. Phoenix refuses `androidtv.download` for every key.
- A Nest, UniFi Protect, Reolink, motionEye, or Netatmo recording named as a `media-source://` ID needs {{label:caps.cap_camera_read.label}} and {{label:perms.levelRead}} on every camera of that integration. If the key can't read one of them, Phoenix refuses all that integration's recordings.
- Google Photos, Immich, iCloud, Synology Photos, System Bridge, Xbox, and uploaded images need {{label:caps.cap_camera_read.label}}, even with pass-through. So does any media source this list doesn't name, such as Frigate's. Grant it only where you'd share every item.
- These media sources need nothing extra: the key's own {{label:settings.aiTaskCard}} images, local media, radio, text-to-speech, Jellyfin, and DLNA servers.
- The agent browses media, such as radio stations, through `media_player.browse_media` on a player that can browse. It needs {{label:perms.levelWrite}} on the player and {{label:caps.cap_service_response.label}}. The list leaves out items the key can't use under the media source rules.
- {{label:settings.aiTaskCard}} attachments must be cameras, image entities, or pictures the same key made with `ai_task.generate_image` since the last restart.
- ESPHome device actions need {{label:perms.levelWrite}} on everything the device can operate, such as its switches, buttons, and locks. Guardrails must allow them on every entity of the device.
- When a target is a script, `homeassistant.turn_on`, `turn_off`, and `toggle` take no data. To pass a script's inputs, the agent uses `script.turn_on`.
- Searching or listing the Music Assistant library needs {{label:caps.cap_service_response.label}} and {{label:perms.levelRead}} on a Music Assistant entity, such as a speaker. Nothing plays, so guardrails don't check these.
- Guardrails must allow `update.install` on every entity of the device. On an ESPHome device, `update.install` needs {{label:caps.cap_esphome_flash.label}} instead of {{label:caps.cap_restart.label}}.
- An entity named in a script's or automation's inputs needs the same access as a target, and guardrails check it. If the key or a guardrail refuses any of them, nothing runs.
- Any input shaped like an entity ID or a 32-character registry ID counts as naming an entity.
- Phoenix refuses an input that selects a device, area, floor, or label. It also refuses `all`, unless the script declares that input as plain data. The agent names each entity instead.

An entity with no unique ID, such as a YAML light or an automation without an `id`, can't be a target. Home Assistant keeps no registry entry for it, so Phoenix refuses the action for every key and tells the agent why.

If an action needs several capabilities, the strictest setting applies. {{label:caps.modeDeny}} refuses it, and {{label:caps.modeConfirm}} holds it for your approval.

Some actions, such as `shell_command`, `rest_command`, or `python_script`, don't declare a target. Phoenix refuses them for every key, pass-through included, whatever target the agent names, even an entity of the action's own domain. Phoenix also refuses a call that names no target, except for restarts, reloads, Music Assistant library reads, and ESPHome device actions.

A custom action declares a target when Home Assistant runs it on its entities, or when its registered schema names `entity_id`.

Phoenix also refuses calendar changes, `homeassistant.reload_config_entry`, and `todo.remove_completed_items`, because they have their own tools.

If an action is still running after 30 seconds, Phoenix reports it as possibly incomplete. The action keeps running even if the app disconnects or the reply stops, with two exceptions. Phoenix cancels `media_player.play_media` if nothing plays within those 30 seconds, and it cancels the rest of a volume change made in steps.

If Home Assistant says an action failed, Phoenix tells the agent to check the result before trying again. Phoenix also passes on Home Assistant's reason for the failure, except for automations, scripts, and scenes.

Allowed by: [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart), [{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit), [{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response), [{{label:caps.cap_notify.label}}](guide:window.capabilities#notify), [{{label:caps.cap_search.label}}](guide:window.capabilities#search) for previews

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-actions)

## Lists and calendars {#lists}

Agents add, change, and remove to-do items and clear completed ones. These changes need only {{label:perms.levelWrite}} on the list. Removing an item is permanent: Phoenix keeps no copy, so you [can't restore it](guide:topic.configurationHistory#not-recorded). The result names the removed items. Phoenix refuses item text that still holds a `<redacted>` mark from a read.

If you approve a removal requested through Phoenix's to-do tool, Phoenix reads the list again first. Items that changed while the request waited stay on the list, and the result names them. If an item named by a raw `todo.remove_item` action changed while the action waited, Phoenix refuses the whole action instead.

Creating, changing, or deleting calendar events also needs {{label:caps.cap_calendar_write.label}}. Guardrails check both to-do and calendar changes. Each calendar change leaves a receipt the agent can check later.

Allowed by: [{{label:caps.cap_calendar_write.label}}](guide:window.capabilities#calendar-write)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-lists)

## Waiting for a change {#waiting}

An agent can wait up to 30 seconds for an entity to change or reach a state, to confirm that an action worked. When the wait ends, Phoenix checks again that the key is still valid and can read the entity.

Allowed by: [{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-waiting)

## Testing triggers and conditions {#testing}

Before saving an automation, an agent can check that a trigger fires, waiting up to 30 seconds, or that a condition holds now. Nothing is saved, and the trigger is removed after the test.

Every entity the trigger or condition reaches must be one the key can read. That includes entities in its templates and every entity of a device, area, floor, or label it targets. For a device trigger, it includes every entity of the device. A device, area, floor, or label with nothing in it is refused like one that doesn't exist.

A condition's templates run in the same separate, limited process as {{label:caps.cap_template_render.label}}, on a copy of the states the key can read. Templates must name entities directly, such as `states('sensor.x')`.

To let an agent test a trigger that uses templates, set {{label:caps.cap_automation_write.label}} to {{label:caps.modeAllow}}. Home Assistant runs those templates itself on every change during the test, without review. Phoenix first tries them in that separate process. If the capability isn't {{label:caps.modeAllow}}, the agent can test the template as a condition instead.

An agent can test state, numeric state, time, time pattern, sun, zone, template, device, and Home Assistant start and shutdown triggers. It can also test entity triggers such as `light.turned_on`. Phoenix refuses every other kind, including event, MQTT, webhook, and conversation triggers.

Allowed by: [{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read). Template triggers also need [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write) set to {{label:caps.modeAllow}}.

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-testing)

## {{label:personas.home_companion.label}} {#home-companion}

A [{{label:personas.home_companion.label}}](guide:window.persona#home-companion) key has one tool. The app sends one plain request, such as "turn off the downstairs lights". Phoenix carries it out with an AI model, checks the result, and reports back.

- It controls lights, fans, switches, toggle helpers, climate, covers, valves, media players, vacuums, humidifiers, and timers.
- It reads binary sensors, weather, calendars, the sun, and temperature, humidity, light, power, energy, and battery sensors, but can't change them.
- Locks, alarms, and cameras are out of its reach.
- Each key handles one request at a time. Each request can call tools up to eight times, lookups included, and can take up to 2 minutes.
- Pass-through and {{label:accessKeys.announceAllLabel}} are always off.

In {{label:agentchat.title}}, {{label:personas.home_companion.label}} uses the chat's model. Everywhere else it uses the {{label:settings.voiceCard}}'s provider and model.

Related: [Voice Agent](guide:topic.homeAssistantFeatures#voice-agent)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-home-companion)

## Automations and scripts {#automations}

Agents read, create, edit, and delete the automations and scripts that Home Assistant's own editor manages. On {{label:caps.modeConfirm}}, the approval shows the new configuration, or the before and after of an edit. Every change is recorded in [{{label:shell.tabChanges}}](guide:topic.configurationHistory).

An automation runs with Home Assistant's access, not the agent's, so the [{{label:accessKeys.permissionsTree}}](guide:window.permissions) doesn't limit what it does. An agent that can write automations or scripts can therefore control devices indirectly.

[Guardrails](guide:window.guardrails#which-rule) apply when an agent saves or starts an automation, but not when the automation's own trigger runs it. To review each change, set the capability to {{label:caps.modeConfirm}}.

- Phoenix changes only the automations and scripts that Home Assistant's editor manages, and refuses ones written by hand elsewhere in YAML.
- In [Phoenix MCP Pro](guide:topic.pro), a key with {{label:caps.cap_yaml_write.label}} can also change automations, scripts, and scenes in files that `configuration.yaml` includes. Items written directly in `configuration.yaml` need the YAML tools, and items in a package stay read-only.
- Agents can read and search automations, scripts, and scenes in a package. When an agent reads one, the result names its package and file, so you can edit it there.
- A new automation or script can't take an ID a package already uses.
- Listing them needs {{label:caps.cap_registry_read.label}}, and shows only those whose entity the key can read.
- Blueprints need {{label:caps.cap_blueprint_write.label}} plus the capability for the blueprint's kind, automation or script. Guardrails [don't apply when an agent saves a blueprint](guide:window.guardrails#which-rule).
- When an agent checks or saves an automation or script, Phoenix tells it about a template trigger or condition that doesn't need a template. Phoenix leaves the template as written.

Allowed by: [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write), [{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write), [{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-automations)

## Scenes {#scenes}

Agents read, create, edit, and delete scenes in Home Assistant's scene editor. To read or change a scene, the key needs {{label:perms.levelWrite}} in the tree on every entity in it. A {{label:rules.modeReadOnly}} or {{label:rules.modeHide}} guardrail on any of them blocks the scene too. A {{label:rules.modeConfirm}} guardrail on one of them doesn't make the change wait for approval.

Editing or deleting a scene also follows [the scene's own guardrail](guide:window.guardrails#which-rule). If that one is {{label:rules.modeConfirm}}, the change waits for your approval. If it's {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}, Phoenix refuses the change.

A group in a scene needs {{label:perms.levelWrite}} too. The group fails this check if the key is denied any member, or if Phoenix can't read its members.

Creating or editing a scene with a lock, alarm, cover, or valve in it, directly or through a group, also needs {{label:caps.cap_physical_control.label}}. On {{label:caps.modeDeny}}, Phoenix refuses the change. On {{label:caps.modeConfirm}}, the change waits for your approval and lists those entities as `physical_entities`.

Allowed by: [{{label:caps.cap_scene_write.label}}](guide:window.capabilities#scene-write), [{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-scenes)

## Helpers {#helpers}

Agents create, edit, and delete helpers: toggles, numbers, text, lists, dates, buttons, counters, timers, schedules, zones, tags, and people. They also manage helpers set up through an integration, such as Template, and change their settings.

An agent can ask which helper types Phoenix can create on your Home Assistant. The list follows Home Assistant's Create helper dialog, but leaves out types Phoenix can't set up, such as One-Time Password (OTP).

- Guardrails check helper changes. If the helper's guardrail is {{label:rules.modeConfirm}}, the change needs approval, even when {{label:caps.cap_helper_write.label}} is {{label:caps.modeAllow}}.
- To change a zone, tag, or person, the key needs {{label:perms.levelWrite}} on it in the tree, and on every device tracker linked to the person. To create one, it needs {{label:perms.levelWrite}} on the whole domain.
- To create a helper through an integration, or change its settings, the key needs {{label:perms.levelWrite}} on every entity the settings name.
- For the other types, only the capability and guardrails limit changes.
- Deleting a Template helper also needs {{label:caps.cap_integration_write.label}}, and {{label:perms.levelWrite}} on every entity the helper owns.
- Helpers defined in YAML can't be changed.

Reading or changing the settings of a helper set up through an integration needs {{label:perms.levelRead}} on every entity the helper owns. Otherwise the helper looks as if it doesn't exist. A helper that owns no entity looks that way too, unless the key is pass-through and no guardrail is {{label:rules.modeReadOnly}} or {{label:rules.modeHide}}.

Settings that name something hidden from the key show as `<redacted>`, and the agent can't send them back. Credentials show the same way. A Template body that names a hidden entity, or that Phoenix can't check, is hidden whole, for pass-through keys too.

Allowed by: [{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write), [{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-helpers)

## Dashboards {#dashboards}

Agents list, create, edit, and delete dashboards, read and search their layouts, change cards, and list the installed custom cards. All of it needs {{label:caps.cap_lovelace_write.label}}, reads included.

- The tree and guardrails don't limit dashboard changes. Entities the key can't read show as `<redacted>`, and so do entities that no longer exist. Phoenix refuses a change that still contains one of these marks.
- To repair a broken card, the agent can list the entities a dashboard names that no longer exist.
- Phoenix refuses a layout that wouldn't display, and a change to a dashboard in YAML mode.
- Deleting a dashboard saves its layout first, so it can be restored.
- The custom card list comes from a browser that opened the panel, refreshed at most every 10 minutes.

Resources, the JavaScript and CSS that every dashboard loads, need {{label:caps.cap_dashboard_resources.label}}.

Allowed by: [{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write), [{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-dashboards)

## Restoring a change {#restore}

An agent can undo one of its own earlier changes to a Template helper, blueprint, Energy setup, dashboard, or dashboard resource. The restore follows the approval setting of the capability that covers the item. An agent sees only its own records.

Allowed by: any of [{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write), [{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write), [{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write), [{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write), [{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

Related: [What a restore can put back](guide:topic.configurationHistory#restore)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-restore)

## Guardrails {#guardrails}

[Guardrails](guide:workspace.guardrails) apply to every agent, whatever its key allows. The `rule` field in the results of `search_entities`, `describe_entity`, and `find_available_actions` names an entity's guardrail, `confirm` or `read_only`. An entity set to {{label:rules.modeAllow}} has no `rule`, and an entity a guardrail hides never appears.

Related: [Which guardrail applies](guide:window.guardrails#which-rule)

## Configuration, templates, and logs {#configuration}

- {{label:caps.cap_config_read.label}} covers Home Assistant's basic setup, the Energy setup, solar forecasts, and blueprints.
- {{label:caps.cap_energy_write.label}} changes one part of the Energy setup. It can't add a second source of a type, and it refuses to change a type that already has several.
- {{label:caps.cap_template_render.label}} renders templates in a separate, limited process. It works on a copy of the states the key can read, for up to 10 seconds.
- {{label:caps.cap_log_read.label}} covers warnings and errors, the logbook, and notifications. The fault log and captured debug records also need {{label:caps.cap_diagnostics.label}}.
- {{label:caps.cap_log_control.label}} changes how much an integration logs, such as enabling debug logging. A change can end after 5 to 120 minutes, last until the next restart or the one after it, or stay until cleared.

By default, only the key that raised an integration's log level can read that integration's debug records. It sees only records written since the change. Capture stops when the level goes back down, Home Assistant restarts, or you revoke the key.

Capture also stops if the integration's level changes outside Phoenix, even to the same level. Unless [{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all) is on in Phoenix MCP Pro, agents can't read the records from debug logging you enabled yourself. Reading those records also needs {{label:caps.cap_debug_read.label}} set to {{label:caps.modeAllow}}.

Entity IDs the key can't read show as `<redacted-entity>` in log and logbook text, such as what triggered an automation.

Template functions that need Home Assistant itself, such as area or device lookups, return nothing.

Before Home Assistant checks a new or changed automation, script, or Template helper, Phoenix test-runs its templates in a separate process. It does the same for a configuration an agent validates. To protect Home Assistant, Phoenix refuses a template that runs too long or stops that process.

Phoenix test-runs only the templates a change adds, not saved ones. If that process stays busy with other requests, Phoenix asks the agent to retry, and nothing changes.

Allowed by: [{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read), [{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write), [{{label:caps.cap_template_render.label}}](guide:window.capabilities#template-render), [{{label:caps.cap_log_read.label}}](guide:window.capabilities#log-read), [{{label:caps.cap_log_control.label}}](guide:window.capabilities#log-control)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-configuration)

## Discovery and diagnostics {#diagnostics}

These tools only read.

- {{label:caps.cap_search.label}} searches and describes entities, areas, and how things relate. It compares an entity's state at two times, or two entities, and finds available actions. It also finds references to entities that no longer exist, wherever the key can read.
- {{label:caps.cap_registry_read.label}} lists areas, floors, zones, devices, labels, automations, scripts, scenes, and helpers.
- {{label:caps.cap_traces.label}} reads how automations ran. A step that used an entity the key can't read, even through a variable, shows no values. The settings, and what a webhook-started run recorded, also need {{label:caps.cap_automation_write.label}} or {{label:caps.cap_script_write.label}}.
- {{label:caps.cap_diagnostics.label}} checks Home Assistant's configuration and reads system health, repairs, installed apps, radio networks, and the ESPHome overview.

If {{label:caps.cap_yaml_edit.label}} is {{label:caps.modeAllow}} or {{label:caps.modeConfirm}}, a configuration check also names the file and line.

Allowed by: [{{label:caps.cap_search.label}}](guide:window.capabilities#search), [{{label:caps.cap_registry_read.label}}](guide:window.capabilities#registry-read), [{{label:caps.cap_traces.label}}](guide:window.capabilities#traces), [{{label:caps.cap_diagnostics.label}}](guide:window.capabilities#diagnostics)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-diagnostics)

## Files and YAML {#files}

{{label:caps.cap_filesystem.label}} lets an agent read text files in the www, themes, and custom_templates folders, up to 1 MiB each. Folder lists come in pages, 500 entries by default and up to 1,000.

Writing files needs Phoenix MCP Pro. {{label:caps.cap_file_write.label}} lets an agent create a file with `write_file`, or replace a file it has read. When a write replaces a file, {{label:shell.tabChanges}} keeps the old content, up to 100,000 bytes.

Phoenix refuses to write text that looks like a password or key. Don't put anything private in www, because anyone who can reach Home Assistant can open files there.

`write_file` refuses to add a tag such as `!secret` to a YAML file or to any file that `configuration.yaml` loads. A theme that refers to a secret sends its value to everyone who signs in.

{{label:caps.cap_yaml_edit.label}} lets an agent read your YAML files, apart from any file with secret in its name, the esphome folder, and hidden files. File names can be in any language, but Phoenix refuses one with control characters or hidden marks that change the text direction.

Values under names that suggest a secret, and comments that mention one, show as `<redacted>`. Phoenix also masks alarm panel and lock codes, and the starting value of a text field in password mode. In a command, it masks a password, for example after curl's `-u` or in an `Authorization` header. A password under an ordinary name is visible.

The tree doesn't apply to YAML files, so the agent sees every entity a file names, even ones the key can't read.

If a file has a YAML mistake, Phoenix gives the agent the line to fix instead of the file.

Writing YAML configuration needs Phoenix MCP Pro, {{label:caps.cap_yaml_write.label}}, and {{label:caps.cap_yaml_edit.label}}. `set_yaml_config` replaces a whole file. `patch_yaml_config` changes one key or list entry and leaves the rest of the file, comments included, as it was.

To change an existing file, both tools need its `content_hash` from a read. {{label:shell.tabChanges}} keeps the earlier version, up to 100,000 bytes.

Phoenix refuses changes to [protected settings](guide:window.capabilities#yaml-write), such as sign-in, packages, and YAML dashboards. It also refuses a whole-file write that still contains a masked value, which keeps `<redacted>` from replacing a real password.

Changes to automations, scripts, and scenes get the same capability, scope, and approval checks as the automation, script, and scene tools. [Some YAML changes](guide:topic.approvalOnAllow#yaml) always wait for your approval, such as a new `shell_command` entry or home location.

Allowed by: [{{label:caps.cap_filesystem.label}}](guide:window.capabilities#filesystem), [{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-files)

## ESPHome {#esphome}

Agents read and search ESPHome device configuration. Phoenix masks passwords, keys, alarm panel and lock codes, every request header value, credentials in web addresses, and comments that mention them. With the ESPHome Device Builder app, agents can also validate, compile, read device logs, analyze memory, and check connections.

If a value in secrets.yaml has eight or more characters, Phoenix masks it wherever it appears, even in a web address or comment. It masks a shorter one only when it's the value of a password or key.

Entity IDs the key can't read show as `<redacted-entity>`, in files and in the Device Builder's output and logs. No agent can read or install a file with secret in its name.

Phoenix also masks substitutions that a password or key uses, even through another substitution. This covers the file and the local packages it includes. If Phoenix can't read a package, such as a remote one, it also masks every substitution that is unused in the files it read.

Phoenix works out a file's device from the file name, the device name it states, and any `use_address` or static IP. A key limited to some devices reads only their files. A file that states its own name, has no `use_address`, and matches no device follows the capability alone.

If a file gets its settings from packages, as files from a Device Builder template do, Phoenix checks the full configuration the Device Builder validates. It takes the device from that configuration's final name and address.

If Phoenix still can't tell a file's device, as with a shared package or a deleted file, the key must reach every ESPHome device.

Changing device files needs Phoenix MCP Pro, {{label:caps.cap_esphome_write.label}}, and {{label:caps.cap_esphome_yaml.label}}. The changes go through the Device Builder. `set_esphome_yaml` replaces a device file and puts back the values that `get_esphome_yaml` showed as `<redacted>`. `delete_esphome_yaml` archives a file. To undo that, unarchive the file in the Device Builder.

`rename_esphome_device` renames a device and installs firmware with the new name, so it also needs {{label:caps.cap_esphome_flash.label}} and {{label:perms.levelWrite}} on everything the device can operate. If the old and new names give the same file name, only the file changes. The device keeps its old name until you install firmware from the file.

{{label:caps.cap_esphome_write.label}} also covers what the Device Builder's own editor does. `add_esphome_component` adds a component, and `set_esphome_automation` and `delete_esphome_automation` change automations. `restore_esphome_version` puts back an earlier version from the Device Builder's history. None of these installs firmware, so the device keeps its current firmware until you install a build.

A change that adds code from outside the file, or an action the device runs in Home Assistant, [always waits for your approval](guide:topic.approvalOnAllow#esphome).

`create_esphome_device` creates a new device file. If an adopted device already has that name, the key needs {{label:perms.levelWrite}} on that device.

`set_esphome_secret` adds a value to the ESPHome `secrets.yaml`, or replaces one. The agent gives the name, and you enter the value when you approve. The request always waits for you, even when the capability is set to {{label:caps.modeAllow}}.

Compiling, cleaning, analyzing memory, and stopping a job need {{label:perms.levelWrite}} on the device. Installing firmware needs {{label:caps.cap_esphome_flash.label}}, {{label:caps.cap_esphome_yaml.label}}, and {{label:perms.levelWrite}} on everything the device can operate. Guardrails also check firmware installs.

Allowed by: [{{label:caps.cap_esphome_yaml.label}}](guide:window.capabilities#esphome-yaml), [{{label:caps.cap_esphome_flash.label}}](guide:window.capabilities#esphome-flash)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-esphome)

## Integrations, devices, and the system {#system}

- With {{label:caps.cap_integration_write.label}}, an agent can rename integrations and their subentries, such as an AI integration's conversation agent. It can also enable and disable integrations, reload or remove them, and remove devices.
- {{label:caps.cap_integration_reconfigure.label}} changes an integration's settings and fixes its repair issues. It also adds subentries, such as an AI integration's conversation agent, and changes their settings.
- Subentry settings and repair fixes always wait for your approval. A conversation agent's settings decide which tools it gets. A repair fix runs the integration's own code.
- Some fixes and subentries include a step Home Assistant runs by itself, such as a migration. Phoenix waits up to 2 minutes for it. A step still running after that carries on, and Phoenix reports the change as unfinished.
- Phoenix can't run a step that opens a sign-in page. Finish that step in Home Assistant.
- Before it asks to make a change, an agent can open the first form of a reconfiguration, subentry, or fix without your approval. Phoenix doesn't submit the form.
- In that form, the agent sees the fields, their labels, the names of a list's choices, and the button text, but not the stored settings.
- If Home Assistant stops a reconfiguration, subentry, or fix, the agent gets Home Assistant's message, such as "Device is already configured". The same goes for creating a helper or changing its settings.
- In Phoenix MCP Pro, `set_core_config` changes the home location and its name, time zone, country, currency, language, or unit system. It needs {{label:caps.cap_core_config.label}}, and every change waits for your approval.
- {{label:workspace.review}} shows you the old and new values, but this tool never tells the agent the stored location.
- In Phoenix MCP Pro, `reinstall_integration` downloads an integration's installed version again from the Marketplace. Use it when the integration can't start because its files are missing or unreadable.
- A reinstall works only for an integration the Marketplace installed. It needs {{label:caps.cap_restart.label}} and always waits for your approval. Home Assistant loads the reinstalled files at its next restart.
- {{label:caps.cap_registry_write.label}} renames entities and devices. It also changes entity IDs, areas, floors, labels, categories, and the unit and decimals a sensor shows. The `recorder.purge_entities` action needs it too, because that action deletes history.
- {{label:caps.cap_statistics_write.label}} adjusts a statistic's sum to remove the spike a replaced or reset meter leaves. If Home Assistant reports an issue for a statistic, it also deletes the statistic or gives it the entity's new unit.
- With {{label:caps.cap_registry_write.label}}, one request can hide, show, enable, disable, label, or categorize up to 500 entities. If it needs approval, one approval covers them all. Phoenix checks each entity separately, so one it can't change doesn't stop the rest.
- {{label:caps.cap_radio_write.label}} changes Zigbee networks, enables Zigbee2MQTT's offline reporting, and changes which Thread network is preferred. Changes to groups, bindings, and device properties also need {{label:caps.cap_physical_control.label}}. Guardrails check changes to a Zigbee device.
- Scanning a Zigbee, Matter, or Z-Wave network to update its map needs both {{label:caps.cap_radio_write.label}} and {{label:caps.cap_diagnostics.label}}.
- {{label:caps.cap_radio_write.label}} also re-interviews a Matter or Z-Wave device, rebuilds a Z-Wave device's routes, and removes a dead Z-Wave device. Guardrails check these changes too.
- Changing a radio device's options, bindings, or groups, re-interviewing it, or removing it needs {{label:perms.levelWrite}} on everything the device can operate. That includes its configuration entities and any entities disabled in Home Assistant.
- A Zigbee device with no entities follows the guardrail of the device, its main device, its area, or its integration. Any guardrail but {{label:rules.modeAllow}} refuses the change, because without an entity the change can't wait for your approval.
- {{label:caps.cap_backup.label}} creates and lists backups, but can't restore one.
- With {{label:caps.cap_restart.label}}, an agent can restart or stop Home Assistant, and install updates except ESPHome ones. Every update waits for your approval. Phoenix tells the agent not to retry a restart on its own.
- {{label:caps.cap_notify.label}} sends a notification, whether through its own tool or by running a notify action.

Phoenix waits up to 45 seconds for a backup to finish. If it takes longer, the backup keeps running.

A backup goes to the locations in Home Assistant's backup settings, or to others the agent picks, but never to Home Assistant Cloud. Without a backup encryption key, the backup isn't encrypted, and neither is the copy of secrets.yaml it includes. If a location is set to store backups unencrypted, the backup goes there unencrypted, even with a key.

Allowed by: [{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write), [{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure), [{{label:caps.cap_registry_write.label}}](guide:window.capabilities#registry-write), [{{label:caps.cap_statistics_write.label}}](guide:window.capabilities#statistics-write), [{{label:caps.cap_radio_write.label}}](guide:window.capabilities#radio-write), [{{label:caps.cap_backup.label}}](guide:window.capabilities#backup), [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart), [{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-system)

## The key's own state {#introspection}

Every key can check its own approval requests and wait up to 30 seconds for up to 50 of them. It can also read its capability summary and audit entries. These need no capability. Requests from another key look like they don't exist.

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-introspection)

## On {{label:settings.voiceCard}}, Assist, and {{label:settings.aiTaskCard}} {#household}

Anyone in the household can speak to Assist or the {{label:settings.voiceCard}}. For someone who isn't a Home Assistant administrator, the key can use at most these five capabilities: {{label:caps.cap_search.label}}, {{label:caps.cap_registry_read.label}}, {{label:caps.cap_physical_control.label}}, {{label:caps.cap_broadcast.label}}, and {{label:caps.cap_service_response.label}}. The rest count as {{label:caps.modeDeny}}.

Phoenix also hides the approval and audit tools and refuses Home Assistant's admin-only actions. If Home Assistant can't identify the person speaking, the same limits apply. They also apply to {{label:settings.aiTaskCard}}, unless Home Assistant names an administrator as the person who started the task.

Related: [Voice Agent, Data Generation, or Assist Tool Provider](guide:topic.homeAssistantFeatures), [Assist and the {{label:settings.voiceCard}}](guide:topic.permissionResolution#household)
