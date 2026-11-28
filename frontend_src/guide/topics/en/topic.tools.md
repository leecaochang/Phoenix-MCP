---
{"id": "topic.tools", "title": "What Agents Can Do", "parent": "topic.about", "order": 30, "keywords": ["tools", "tool list", "MCP tools", "what can an agent do", "tools/list"], "sectionKeywords": {"rules": ["deny", "hidden tool", "announce all tools", "result size"], "reading": ["get_state", "get_history", "get_statistics", "search_statistics", "get_entity_image", "get_calendar_events", "get_todo_items", "GetLiveContext", "GetDateTime", "history", "statistics", "camera"], "controlling": ["HassTurnOn", "HassTurnOff", "HassLightSet", "HassFanSetSpeed", "HassClimateSetTemperature", "HassSetPosition", "HassStopMoving", "HassMediaPause", "HassMediaSearchAndPlay", "HassSetVolume", "HassVacuumStart", "HassCancelAllTimers", "HassBroadcast", "native tools", "lock", "cover", "HassMediaNext", "HassMediaPrevious", "HassMediaUnpause", "HassMediaPlayerMute", "HassMediaPlayerUnmute", "HassSetVolumeRelative", "HassVacuumCleanArea", "HassVacuumReturnToBase"], "actions": ["call_service", "dry_run_service", "service", "action", "reload", "restart", "response data", "attachments", "media-source"], "lists": ["set_todo_item", "create_calendar_event", "update_calendar_event", "delete_calendar_event", "get_calendar_write", "to-do", "calendar"], "waiting": ["watch_entity", "wait for state"], "testing": ["test_trigger", "test_condition", "test automation", "trigger", "condition"], "home-companion": ["home_request", "household request"], "automations": ["list_automations", "get_automation", "create_automation", "edit_automation", "delete_automation", "list_scripts", "get_script", "create_script", "edit_script", "delete_script", "create_blueprint", "edit_blueprint", "delete_blueprint", "blueprint", "indirect control", "package", "packages"], "scenes": ["list_scenes", "get_scene", "create_scene", "edit_scene", "delete_scene"], "helpers": ["list_helpers", "create_helper", "edit_helper", "delete_helper", "get_helper_settings", "set_helper_settings", "input_boolean", "counter", "timer", "zone", "Template helper"], "dashboards": ["list_dashboards", "create_dashboard", "edit_dashboard", "delete_dashboard", "get_dashboard_config", "set_dashboard_config", "add_dashboard_card", "edit_dashboard_card", "delete_dashboard_card", "patch_dashboard", "list_dashboard_cards", "list_dashboard_resources", "set_dashboard_resource", "Lovelace", "custom cards"], "restore": ["restore_configuration", "undo", "roll back"], "mesa": ["mesa_query_profiles", "mesa_get_profile", "mesa_explain_profile", "mesa_get_caller_context", "mesa_request_lease", "mesa_release_lease", "lease"], "configuration": ["get_config", "get_energy_config", "get_solar_forecast", "edit_energy_config", "list_blueprints", "get_blueprint", "render_template", "get_logs", "get_log_detail", "get_logbook", "get_notifications", "list_integration_log_levels", "set_integration_log_level", "template", "logbook", "debug logging"], "diagnostics": ["search_entities", "get_overview", "describe_area", "describe_entity", "find_available_actions", "get_relationships", "whatif", "compare_states", "compare_entities", "recent_activity", "recognize_intent", "list_areas", "list_floors", "list_zones", "list_devices", "get_device", "list_labels", "get_automation_traces", "check_ha_config", "validate_automation_or_script", "get_system_health", "get_repairs", "get_radio_network", "get_esphome_overview", "get_phoenix_diagnostics", "traces"], "files": ["list_files", "read_file", "get_yaml_config", "www", "themes", "custom_templates", "secrets.yaml"], "esphome": ["get_esphome_yaml", "search_esphome_yaml", "validate_esphome_yaml", "compile_esphome_firmware", "install_esphome_firmware", "get_esphome_device_logs", "analyze_esphome_memory", "Device Builder", "firmware", "list_esphome_devices", "get_esphome_board", "get_esphome_component", "get_esphome_automations", "get_esphome_history", "check_esphome_connectivity", "clean_esphome_build", "decode_esphome_backtrace", "list_esphome_jobs", "get_esphome_job", "wait_for_esphome_job", "cancel_esphome_job"], "system": ["list_integrations", "set_integration", "set_integration_enabled", "reload_integration", "remove_integration", "reconfigure_integration", "remove_device", "set_entity", "delete_entity", "set_device", "set_area_or_floor", "set_label_or_category", "repair_statistic", "statistics", "list_backups", "create_backup", "restart_ha", "send_notification", "Zigbee", "ZHA", "backup", "rename", "get_radio_device", "scan_radio_network", "permit_zigbee_join", "reinterview_radio_device", "rebuild_zwave_routes", "remove_zwave_failed_node", "Z-Wave", "remove_zigbee_device", "configure_zigbee_reporting", "set_zigbee_device_options", "set_zigbee_device_property", "set_zigbee_binding", "get_zigbee_groups", "create_zigbee_group", "set_zigbee_group_members", "remove_zigbee_group", "set_thread_preferred_network", "Thread", "Matter", "enable_zigbee_availability", "availability", "fix_repair", "set_integration_subentry", "subentry", "repair fix"], "introspection": ["get_approval_status", "wait_for_approval", "get_capability_summary", "get_audit_summary"], "household": ["family member", "non-admin", "voice", "Assist", "AI Task", "household"]}, "covers": ["custom_components/phoenix_mcp/tool_defs.py", "custom_components/phoenix_mcp/tool_catalog.py", "custom_components/phoenix_mcp/tool_dispatch.py", "custom_components/phoenix_mcp/tool_registration.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/log_read.py", "custom_components/phoenix_mcp/template_sandbox.py", "custom_components/phoenix_mcp/home_companion.py", "custom_components/phoenix_mcp/home_companion_turn.py", "custom_components/phoenix_mcp/household_authority.py", "custom_components/phoenix_mcp/tools/", "custom_components/phoenix_mcp/mesa_tools.py", "custom_components/phoenix_mcp/authoring_validation.py", "custom_components/phoenix_mcp/card_catalog.py", "custom_components/phoenix_mcp/esphome_builder.py", "custom_components/phoenix_mcp/esphome_yaml.py", "custom_components/phoenix_mcp/history_summary.py", "custom_components/phoenix_mcp/proxy_diagnostics.py", "custom_components/phoenix_mcp/radio.py", "custom_components/phoenix_mcp/matter_radio.py", "custom_components/phoenix_mcp/zwave_radio.py", "custom_components/phoenix_mcp/repair_text.py", "custom_components/phoenix_mcp/recorder_queries.py", "custom_components/phoenix_mcp/service_targets.py", "custom_components/phoenix_mcp/system_log_payload.py", "custom_components/phoenix_mcp/template_diagnostics.py", "custom_components/phoenix_mcp/template_render.py", "custom_components/phoenix_mcp/template_scope.py", "custom_components/phoenix_mcp/template_worker.py", "custom_components/phoenix_mcp/tool_contracts.py", "custom_components/phoenix_mcp/routing/tool_routing.py", "custom_components/phoenix_mcp/yaml_includes.py", "custom_components/phoenix_mcp/logger_control.py", "custom_components/phoenix_mcp/home_companion_response.py", "custom_components/phoenix_mcp/debug_capture.py", "custom_components/phoenix_mcp/fault_log.py", "frontend_src/utils/card_harvest.ts", "frontend_src/utils/dashboard_page.ts", "custom_components/phoenix_mcp/esphome_constants.py", "custom_components/phoenix_mcp/template_limits.py", "custom_components/phoenix_mcp/tool_reference_data.py", "frontend_src/guide/reference.ts", "frontend_src/guide/tool_reference.json"]}
---
An agent works through tools. The [Tool Reference](guide:topic.toolReference) lists every tool with its parameters and an example call.

Two settings decide every action. [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities) decide what kind of thing an agent can do. The [{{label:accessKeys.permissionsTree}}](guide:window.permissions) decides which entities it can do it to.

## How capabilities apply {#rules}

- If a tool's capability is {{label:caps.modeDeny}}, Phoenix doesn't offer it to the agent. Phoenix refuses a call to it before it runs.
- **{{label:accessKeys.announceAllLabel}}** lists every tool anyway, for troubleshooting. The agent still can't use the hidden ones.
- Confirm holds a change for your approval. Reads that use the same capability run straight away.
- A result that lists many entities stops at about 64 KB.

Pass-through allows most read capabilities without setting them. Every capability that changes something keeps its own setting.

Related: [Deny, Allow, and Confirm](guide:window.capabilities#modes), [What pass-through opens](guide:topic.passThrough)

## Reading the home {#reading}

Agents read current states, history, statistics, calendars, to-do lists, and a summary of the whole home. They see only the entities the tree lets them read. Sensitive attributes are always removed.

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

Agents turn things on and off, set lights, fans, climate, covers, and volume, control media and vacuums, and cancel timers. These are the same commands Home Assistant's own assistant uses. Every target needs Write in the tree.

Assist and the Voice Agent tell Phoenix which device, such as a voice satellite, heard the request. An external app can name its device too: see [Agent Endpoints](guide:topic.agentEndpoints#device).

If the key can read that device and two entities share a name, a command using it acts on the one in the device's area. Phoenix also tells the agent the area.

Locks, alarms, covers, and valves also need {{label:caps.cap_physical_control.label}}. So does any other action that reaches one, such as an integration's own unlock action. A raw device command such as `zwave_js.set_value` needs it too, whichever entity it names. On Confirm, a command that includes one waits for your approval. On Deny, the agent can't control them.

A raw Z-Wave or ISY command works on the whole device. The agent needs Write on everything the device can operate, such as its locks, lights, and switches. MESA checks every entity of the device. A Z-Wave multicast with `broadcast` on is refused, because it reaches every device on the network.

Announcing a message through Assist satellites, or starting a conversation on one, needs {{label:caps.cap_broadcast.label}}. MESA also checks every command.

Allowed by: [{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control), [{{label:caps.cap_broadcast.label}}](guide:window.capabilities#broadcast)

Related: [How MESA decides](guide:topic.mesaRules)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-controlling)

## Running any action {#actions}

Agents can also run Home Assistant actions on targets they can write, and preview the result first. The target must be one the action works on, so `light.turn_on` on a switch is refused. `homeassistant.turn_on`, `turn_off`, `toggle`, and `update_entity` work on anything. A few actions need more:

- Restarting or stopping Home Assistant needs {{label:caps.cap_restart.label}}. So does installing an update, which always needs your approval.
- Reloading automations, scripts, scenes, helpers, or the core configuration needs {{label:caps.cap_yaml_edit.label}}.
- An action's returned data needs {{label:caps.cap_service_response.label}}. Without it, most actions still run but return no data. Actions that only return data, such as `weather.get_forecasts`, are refused.
- Notify actions, which send messages, need {{label:caps.cap_notify.label}}. So does an integration's own action that sends through a notify entity. A legacy notify action other than a phone's always needs your approval.
- Announcements need {{label:caps.cap_broadcast.label}}: `assist_satellite.announce`, `start_conversation` and `ask_question`, `music_assistant.play_announcement`, `media_player.play_media` with `announce`, and `tts.speak`. `tts.speak` also needs Write on every speaker it names. Ordinary playback needs only Write.
- A camera or image named in an action's data as `media-source://camera/<entity_id>` or `media-source://image/<entity_id>` needs {{label:caps.cap_camera_read.label}} and Read on it, as with any still.
- A Nest, UniFi Protect, Reolink, motionEye, or Netatmo recording named as a `media-source://` ID needs {{label:caps.cap_camera_read.label}} and Read on every camera of that integration. One hidden camera blocks them all.
- Google Photos, Immich, iCloud, Synology Photos, System Bridge, Xbox, and uploaded images need {{label:caps.cap_camera_read.label}}, even with pass-through. So does any media source this list doesn't name, such as Frigate's. Grant it only where you'd share every item.
- A key's own AI Task images, local media, radio, spoken text, and Jellyfin and DLNA servers need nothing extra.
- AI Task attachments must be cameras, images, or a picture the same key made with `ai_task.generate_image` since the last restart.
- ESPHome device actions need Write on everything the device can operate, such as its switches, buttons, and locks. They must pass MESA on every entity of the device. MESA doesn't check reloads or restarts.
- `homeassistant.turn_on`, `turn_off`, and `toggle` take no data when a target is a script. Use `script.turn_on` to pass its inputs.
- Searching or listing the Music Assistant library needs {{label:caps.cap_service_response.label}} and Read on a Music Assistant entity, such as a speaker. Nothing plays, so MESA doesn't check these either.
- `update.install` must pass MESA on every entity of the device. On an ESPHome device it also needs {{label:caps.cap_esphome_flash.label}}.
- An entity named in a script's or automation's inputs needs the same access as a target, and MESA checks it. If one falls short, nothing runs.
- Any input shaped like an entity ID or a 32-character registry ID counts as naming an entity.
- An input that selects a device, area, floor, or label is refused, and so is `all` unless the script declares that input as plain data. Name each entity instead.

An entity with no unique ID, such as a YAML light or an automation without an `id`, can't be a target. Home Assistant keeps no registry entry for it, so Phoenix refuses the action for every key and tells the agent why.

An action that needs several capabilities follows the strictest. Deny refuses it, and Confirm holds it for your approval.

An action that doesn't declare a target, such as `shell_command`, `rest_command`, or `python_script`, is refused for every key, pass-through included. That holds whatever target the agent names, even an entity of the action's own domain. Other actions without a target are refused too.

A custom action declares a target when Home Assistant runs it on its entities, or when its registered schema names `entity_id`.

Calendar changes, `homeassistant.reload_config_entry`, and `todo.remove_completed_items` are refused as well, because they have their own tools. If an action is still running after 30 seconds, Phoenix reports it as possibly incomplete. If Home Assistant says an action failed, the agent gets the reason and is told to check the result before trying again.

Allowed by: [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart), [{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit), [{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response), [{{label:caps.cap_notify.label}}](guide:window.capabilities#notify), [{{label:caps.cap_search.label}}](guide:window.capabilities#search) for previews

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-actions)

## Lists and calendars {#lists}

Agents add, change, and remove to-do items and clear completed ones, which needs only Write on the list. Removing an item is permanent: Phoenix keeps no copy, so you [can't restore it](guide:topic.configurationHistory#not-recorded). The result names what went. Item text that still holds a `<redacted>` mark from a read is refused.

If you approve a removal requested through Phoenix's to-do tool, Phoenix reads the list again first. An item that changed while the request waited stays, and the result says which. A raw `todo.remove_item` action is refused instead if any item it names changed while it waited.

Agents create, change, and delete calendar events, which also needs {{label:caps.cap_calendar_write.label}}. MESA checks both to-do and calendar changes. Each calendar change leaves a receipt the agent can check later.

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

Templates in a trigger need {{label:caps.cap_automation_write.label}} set to {{label:caps.modeAllow}}, because Home Assistant runs them itself on every change during the test, with no review. Phoenix first tries them in that separate process. If the capability isn't {{label:caps.modeAllow}}, test the template as a condition.

An agent can test these kinds of trigger: state, numeric state, time, time pattern, sun, Home Assistant, zone, template, device, and entity triggers such as `light.turned_on`. Phoenix refuses every other kind, including event, MQTT, webhook, and conversation triggers.

Allowed by: [{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read); template triggers also need [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write) set to {{label:caps.modeAllow}}

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-testing)

## Home Companion {#home-companion}

A [{{label:personas.home_companion.label}}](guide:window.persona#home-companion) key offers a single tool. The app sends one plain request, such as "turn off the downstairs lights". Phoenix carries it out with its own model, checks the result, and reports back.

- It controls lights, fans, switches, climate, covers, valves, media players, vacuums, humidifiers, and timers.
- It reads sensors, weather, calendars, and the sun, but can't change them. Sensors are limited to temperature, humidity, light, power, energy, and battery.
- Locks, alarms, and cameras are out of its reach.
- Each key handles one request at a time, with up to 8 actions and 2 minutes per request.
- Pass-through and **{{label:accessKeys.announceAllLabel}}** are always off.

In Agent Chat it uses the chat's model. Everywhere else it uses the Voice Agent's provider and model.

Related: [Voice Agent](guide:topic.homeAssistantFeatures#voice-agent)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-home-companion)

## Automations and scripts {#automations}

Agents read, create, edit, and delete the automations and scripts that Home Assistant's own editor manages. On Confirm, the approval shows the new configuration, or the before and after of an edit. Every change is kept in [{{label:shell.tabChanges}}](guide:topic.configurationHistory).

An automation runs as Home Assistant, not as the agent. Its actions aren't limited by the key's tree or by MESA. So these capabilities let an agent control devices indirectly. Use Confirm to review each one.

- Only the editor's own files change. Automations and scripts written by hand elsewhere in YAML are refused.
- Automations, scripts, and scenes in a package are read and searched, but never changed. Reading one names its package and file, so you can edit it there.
- A new automation or script can't take an ID a package already uses.
- Listing them needs {{label:caps.cap_registry_read.label}}, and shows only those whose entity the key can read.
- Blueprints need {{label:caps.cap_blueprint_write.label}} plus the capability for the blueprint's kind, automation or script.
- When an agent checks or saves an automation or script, Phoenix tells it about a template trigger or condition that doesn't need a template. Phoenix leaves the template as written.
- In those cases, a state, numeric state, or time trigger does the same job as the template trigger. A state or numeric state condition does the same job as the template condition.

Allowed by: [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write), [{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write), [{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-automations)

## Scenes {#scenes}

Agents read, create, edit, and delete scenes in Home Assistant's scene editor. Every entity in a scene needs Write in the tree, even just to read the scene. MESA doesn't check scene changes.

A group in a scene needs Write too. The group fails this check if the key is denied one of its members, or if Phoenix can't read them.

Creating or editing a scene with a lock, alarm, cover, or valve in it, directly or through a group, also needs {{label:caps.cap_physical_control.label}}. On Deny, the change is refused. On Confirm, it waits for your approval and lists them as `physical_entities`.

Allowed by: [{{label:caps.cap_scene_write.label}}](guide:window.capabilities#scene-write), [{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-scenes)

## Helpers {#helpers}

Agents create, edit, and delete helpers: toggles, numbers, text, lists, dates, buttons, counters, timers, schedules, zones, tags, and people. They also manage helpers set up through an integration, such as Template, and change their settings.

An agent can ask which helper types your Home Assistant offers. It gets the same list as the Create helper dialog in Home Assistant.

- MESA checks helper changes. A MESA Confirm asks for its own approval, even when {{label:caps.cap_helper_write.label}} is Allow.
- Only zones, tags, and people follow the tree. Other helpers are limited by the capability and MESA alone, apart from the settings rule in this section.
- Deleting a Template helper also needs {{label:caps.cap_integration_write.label}}.
- Helpers defined in YAML can't be changed.

Reading or changing the settings of a helper set up through an integration needs Read on every entity the helper owns. Otherwise the helper looks as if it doesn't exist. So does a helper that owns no entity, unless the key is pass-through.

Settings that name something hidden from the key show as `<redacted>`, and the agent can't send them back. Credentials show the same way. A Template body that names a hidden entity, or that Phoenix can't check, is hidden whole, for pass-through keys too.

Allowed by: [{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write), [{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-helpers)

## Dashboards {#dashboards}

Agents list, create, edit, and delete dashboards, read and search their layouts, change cards, and list the installed custom cards. All of it needs {{label:caps.cap_lovelace_write.label}}, reads included.

- The tree and MESA don't limit dashboard changes. Entities the key can't read show as `<redacted>`, and a change that still contains one is refused.
- A layout that wouldn't display is refused, and so is a change to a dashboard in YAML mode.
- Deleting a dashboard saves its layout first, so it can be restored.
- The custom card list comes from a browser that opened the panel, refreshed at most every 10 minutes.

Resources, the JavaScript and CSS that every dashboard loads, need {{label:caps.cap_dashboard_resources.label}}.

Allowed by: [{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write), [{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-dashboards)

## Restoring a change {#restore}

An agent can put back one of its own earlier changes to a Template helper, blueprint, Energy setup, dashboard, or dashboard resource. It asks for a receipt first, then sends the restore. The restore goes through the usual approval for that capability. An agent sees only its own records.

Allowed by: any of [{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write), [{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write), [{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write), [{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write), [{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

Related: [What a restore can put back](guide:topic.configurationHistory#restore)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-restore)

## MESA profiles {#mesa}

Agents read the MESA profiles of entities they can read, and see why a profile resolved the way it did. They can also take a short lease, up to 30 seconds, on entities they can write. A lease tells others the agent is working there. It grants nothing.

When a profile's reason or limit names an entity the key can't read, the agent sees `<redacted-entity>` and not the state the limit watches for.

Allowed by: [{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)

Related: [How MESA decides](guide:topic.mesaRules)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-mesa)

## Configuration, templates, and logs {#configuration}

- {{label:caps.cap_config_read.label}} covers Home Assistant's basic setup, the Energy setup, solar forecasts, and blueprints.
- {{label:caps.cap_energy_write.label}} changes one part of the Energy setup. It can't add a second source of a type, and it refuses to change a type that already has several.
- {{label:caps.cap_template_render.label}} renders templates in a separate, limited process. It works on a copy of the states the key can read, for up to 10 seconds.
- {{label:caps.cap_log_read.label}} covers warnings and errors, the logbook, and notifications. The fault log and captured debug records also need {{label:caps.cap_diagnostics.label}}.
- {{label:caps.cap_log_control.label}} changes how much an integration logs, such as turning on debug logging. A change can end after 5 to 120 minutes, last until the next restart, or stay until cleared.

Only the key that turned an integration up reads its debug records, and only those written since. Capture stops when the level goes back down, Home Assistant restarts, or you revoke the key.

Capture also stops when the integration's level is changed outside Phoenix, even to the same level. Debug logging you turned on yourself stays out of their reach.

Entity IDs the key can't read show as `<redacted-entity>` in log and logbook text, such as what triggered an automation.

Template functions that need Home Assistant itself, such as area or device lookups, return nothing.

Phoenix tries the templates in a new or changed automation, script, or Template helper in that same process, before Home Assistant checks them. It does the same for a configuration an agent validates. A template that runs too long or stops the process is refused, so it can't stall or stop Home Assistant.

Phoenix tries only the templates a change adds. It doesn't try saved ones again. If that process stays busy with other requests, the agent is asked to retry, and nothing changes.

Allowed by: [{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read), [{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write), [{{label:caps.cap_template_render.label}}](guide:window.capabilities#template-render), [{{label:caps.cap_log_read.label}}](guide:window.capabilities#log-read), [{{label:caps.cap_log_control.label}}](guide:window.capabilities#log-control)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-configuration)

## Discovery and diagnostics {#diagnostics}

These tools only read. They help an agent find its way before it acts.

- {{label:caps.cap_search.label}} searches and describes entities, areas, and how things relate. It compares an entity's state at two times, or two entities, and finds available actions. It also finds references to entities that no longer exist, wherever the key can read.
- {{label:caps.cap_registry_read.label}} lists areas, floors, zones, devices, labels, automations, scripts, scenes, and helpers.
- {{label:caps.cap_traces.label}} reads how automations ran. A step that used an entity the key can't read, even through a variable, shows no values. The settings, and what a webhook-started run recorded, also need {{label:caps.cap_automation_write.label}} or {{label:caps.cap_script_write.label}}.
- {{label:caps.cap_diagnostics.label}} checks Home Assistant's configuration and reads system health, repairs, installed apps, radio networks, and the ESPHome overview.

A configuration check names the file and line only when {{label:caps.cap_yaml_edit.label}} isn't Deny.

Allowed by: [{{label:caps.cap_search.label}}](guide:window.capabilities#search), [{{label:caps.cap_registry_read.label}}](guide:window.capabilities#registry-read), [{{label:caps.cap_traces.label}}](guide:window.capabilities#traces), [{{label:caps.cap_diagnostics.label}}](guide:window.capabilities#diagnostics)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-diagnostics)

## Files and YAML {#files}

{{label:caps.cap_filesystem.label}} lets an agent read text files in the www, themes, and custom_templates folders, up to 1 MiB each. Folder lists come in pages, 500 entries by default and up to 1,000. It can't write these files.

{{label:caps.cap_yaml_edit.label}} lets an agent read your YAML files, apart from any file with secret in its name, the esphome folder, and hidden files. Names in any language work, but a file name with control characters or hidden marks that change the text direction is refused.

Values under names that suggest a secret show as `<redacted>`, and so do comments that mention one. So does a password in a command, such as curl's `-u` or an `Authorization` header. A password under an ordinary name is visible.

The tree doesn't apply to YAML files, so the agent sees every entity a file names, even ones the key can't read.

A file with a YAML mistake isn't shown. The agent gets the line to fix instead. No tool writes YAML configuration.

Allowed by: [{{label:caps.cap_filesystem.label}}](guide:window.capabilities#filesystem), [{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-files)

## ESPHome {#esphome}

Agents read and search ESPHome device configuration. Passwords, keys, every request header value, credentials in web addresses, and comments that mention them are masked. With the ESPHome Device Builder app, they can also validate, compile, read device logs, analyze memory, and check connections. Without the app, only reading and searching remain.

Phoenix masks any value of 8 or more characters from secrets.yaml wherever it appears, even inside a web address or a comment. It masks a shorter one only when it's the value of a password or key.

Entity IDs the key can't read show as `<redacted-entity>`, in files and in the Device Builder's output and logs. No agent can read or install a file with secret in its name.

A substitution that a password or key uses is masked too, directly or through another substitution, in the file or in a local package it includes. If the file uses a remote package, every substitution no local file uses is masked too.

Phoenix works out a file's device from the file name, the device name it states and any `use_address` or static IP. A key limited to some devices reads only their files. A file that states its own name and matches no device follows the capability alone.

A file whose device Phoenix can't tell, such as a shared package or a deleted file, needs a key that reaches every ESPHome device.

Compiling, cleaning, and memory analysis need Write on the device. Installing firmware needs {{label:caps.cap_esphome_flash.label}}, {{label:caps.cap_esphome_yaml.label}}, and Write on the device. MESA also checks it.

Allowed by: [{{label:caps.cap_esphome_yaml.label}}](guide:window.capabilities#esphome-yaml), [{{label:caps.cap_esphome_flash.label}}](guide:window.capabilities#esphome-flash)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-esphome)

## Integrations, devices, and the system {#system}

- {{label:caps.cap_integration_write.label}} adds, enables, disables, reloads, and removes integrations, and removes devices.
- {{label:caps.cap_integration_reconfigure.label}} changes an integration's settings. It also adds or changes subentries, such as an AI agent, and fixes repair issues.
- Subentries and repair fixes always wait for your approval. An AI agent subentry's settings decide which tools it gets. A fix runs the integration's own code.
- Some fixes and subentries include a step Home Assistant runs by itself, such as a migration. Phoenix waits up to 2 minutes for it. A step still running after that carries on, and Phoenix reports the change as unfinished.
- Phoenix can't run a step that opens a sign-in page. Finish that step in Home Assistant.
- Before it asks to make a change, an agent can open the first form of a reconfiguration, subentry, or fix without your approval. Phoenix doesn't submit the form.
- In that form, the agent sees the fields, their labels, the names of a list's choices, and the button text, but not the stored settings.
- If Home Assistant stops a reconfiguration, subentry, or fix, the agent gets Home Assistant's message, such as "Device is already configured". The same goes for creating a helper or changing its settings.
- {{label:caps.cap_registry_write.label}} renames entities and devices. It also changes entity IDs, areas, floors, labels, categories, and the unit and decimals a sensor shows. The `recorder.purge_entities` action needs it too, because that action deletes history.
- {{label:caps.cap_statistics_write.label}} adjusts a statistic's sum to remove the spike a replaced or reset meter leaves. If Home Assistant reports an issue for a statistic, it also deletes the statistic or gives it the entity's new unit.
- With {{label:caps.cap_registry_write.label}}, one request can hide, show, enable, disable, label, or categorize up to 500 entities. If it needs approval, one approval covers them all. Phoenix checks each entity separately, so one it can't change doesn't stop the rest.
- {{label:caps.cap_radio_write.label}} changes Zigbee networks, turns on Zigbee2MQTT's offline reporting, and changes which Thread network is preferred. Changes to groups, bindings, and device properties also need {{label:caps.cap_physical_control.label}}. MESA checks changes to a Zigbee device.
- Scanning a Zigbee, Matter, or Z-Wave network to update its map needs both {{label:caps.cap_radio_write.label}} and {{label:caps.cap_diagnostics.label}}.
- {{label:caps.cap_radio_write.label}} also re-interviews a Matter or Z-Wave device, rebuilds a Z-Wave device's routes, and removes a dead Z-Wave device. MESA checks these changes too, as it does for a Zigbee device.
- A Zigbee device with no entities gives MESA nothing to check, so Advisory warns and goes ahead. MESA refuses when it's Enforced, when it failed to start, or when you stored a profile for that device.
- {{label:caps.cap_backup.label}} creates and lists backups, but can't restore one.
- {{label:caps.cap_restart.label}} restarts or stops Home Assistant and installs updates, and every update waits for your approval. Phoenix tells the agent not to retry a restart on its own.
- {{label:caps.cap_notify.label}} sends a notification, whether through its own tool or by running a notify action.

Phoenix waits up to 45 seconds for a backup to finish. If it takes longer, the backup keeps running.

A backup goes to the locations in Home Assistant's backup settings, or to others the agent picks, but never to Home Assistant Cloud. Without a backup encryption key, the backup isn't encrypted, and neither is the copy of secrets.yaml it includes. If a location is set to store backups unencrypted, the backup goes there unencrypted, even with a key.

Allowed by: [{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write), [{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure), [{{label:caps.cap_registry_write.label}}](guide:window.capabilities#registry-write), [{{label:caps.cap_statistics_write.label}}](guide:window.capabilities#statistics-write), [{{label:caps.cap_radio_write.label}}](guide:window.capabilities#radio-write), [{{label:caps.cap_backup.label}}](guide:window.capabilities#backup), [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart), [{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-system)

## The key's own state {#introspection}

Every key can check its own approval requests and wait up to 30 seconds for up to 50 of them. It can also read its capability summary and audit entries. These need no capability. Requests from another key look like they don't exist.

Every tool in this group, with its parameters: [Tool Reference](guide:topic.tools-introspection)

## On Voice, Assist, and AI Task {#household}

Anyone in the household can speak to Assist or the Voice Agent. For someone who isn't a Home Assistant administrator, the key keeps five capabilities at most. They are {{label:caps.cap_search.label}}, {{label:caps.cap_registry_read.label}}, {{label:caps.cap_physical_control.label}}, {{label:caps.cap_broadcast.label}}, and {{label:caps.cap_service_response.label}}. The rest count as Deny.

The approval and audit tools are hidden too, and Home Assistant's admin-only actions are refused. A speaker Home Assistant can't identify is treated the same way. AI Task runs the same way, unless Home Assistant names an administrator as the person who started the task.

Related: [Voice Agent, AI Task, or Assist Tool Provider](guide:topic.homeAssistantFeatures), [Assist and the Voice Agent](guide:topic.permissionResolution#household)
