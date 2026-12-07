"""English source text of the generated operator catalog sections.

scripts/gen_diff_catalog.py writes these templates into the English catalog, and
the locale catalogs carry their translations: edit a template here, then regenerate.
"""

from collections.abc import Mapping
from types import MappingProxyType

from .const import MESA_SUGGEST_RISKY_DOMAINS

# The suggestion reason an operator reads, and which is written verbatim into a
# profile's control_reason when they Apply. English stays the stored form (like
# a diff summary, it is the record); the panel renders the key in its own
# language. Keys are mirrored into translations/en.json by
# scripts/gen_diff_catalog.py, so never hand-edit that section.
MESA_SUGGESTION_TEMPLATES: Mapping[str, str] = MappingProxyType({
    "blast_radius.risky.one": (
        "This {noun} touches {count} risky entity ({shown}) and has no MESA profile of "
        "its own. An agent allowed to trigger it controls those entities indirectly, "
        "bypassing their own profiles."
    ),
    "blast_radius.risky.other": (
        "This {noun} touches {count} risky entities ({shown}) and has no MESA profile of "
        "its own. An agent allowed to trigger it controls those entities indirectly, "
        "bypassing their own profiles."
    ),
    "blast_radius.fanout": (
        "This {noun} has no MESA profile of its own and references many entities ({count}), "
        "so one trigger has a wide blast radius."
    ),
    "naked_risky.domain": (
        "{domain} entities with no MESA profile at any level: {count}. This domain "
        "{concern}. A domain-level profile covers them all.{baseline_note}"
    ),
    "naked_risky.entity": (
        "No MESA profile covers this entity at any level, and it {concern}.{baseline_note}"
    ),
})

# The domain nouns and the trailing baseline note the templates interpolate. Each
# domain's concern clause is interpolated INTO a reason template, so it needs its
# own catalog entry: translating the sentence but not the clause spliced into it
# produces a half-translated line. Derived from MESA_SUGGEST_RISKY_DOMAINS so the
# two cannot drift.
MESA_SUGGESTION_PHRASES: Mapping[str, str] = MappingProxyType({
    "noun.automation": "automation",
    "noun.script": "script",
    "noun.scene": "scene",
    "shown.more": "{shown} + {extra} more",
    "baseline_note": (
        " Prohibited matches the built-in baseline for this domain, so the profile makes "
        "that intent explicit. To allow agent control behind admin approval instead, "
        "choose Confirm in Profile Editor before saving. Approval applies while MESA is enforced."
    ),
    **{f"concern.{domain}": concern for domain, (_mode, concern) in MESA_SUGGEST_RISKY_DOMAINS.items()},
})

# Approval diff summaries, as format templates keyed by a stable slug.
#
# The record stores the English `summary` plus `summary_key` and `summary_params`, so the
# panel renders the operator's language and History never freezes the language at creation.
# scripts/gen_diff_catalog.py generates the catalog's `diff.*` entries from this dict.
#
# Placeholders are `{name}` only, which str.format, the panel and HA's translation loader
# all understand. A variant suffix (.mesa, .section, .device) is a separate key, so a
# translator can move the clause.
DIFF_SUMMARY_TEMPLATES: Mapping[str, str] = MappingProxyType({
    "create_calendar_event": "Create calendar event",
    "update_calendar_event": "Update calendar event",
    "delete_calendar_event": "Delete calendar event",
    "configuration_recovery.restore": "Restore saved configuration for {resource}",
    "configuration_recovery.acknowledge": "Check configuration after an interrupted change to {resource}",
    "restore.template_helper": "Restore Template helper configuration",
    "restore.blueprint": "Restore blueprint source '{label}'",
    # Phoenix MCP Pro's file writes; the Marketplace edition never records these.
    "restore.file": "Restore file '{label}'",
    "file.create": "Create file '{path}'",
    "file.write": "Replace file '{path}'",
    "restore.yaml_file": "Restore YAML file '{label}'",
    "yaml.set": "Replace YAML file '{file}'",
    "yaml.set.removing": "Replace YAML file '{file}' and remove {keys}",
    "yaml.set.removing_entry": "Replace YAML file '{file}' and remove one entry",
    "yaml.set.removing_entries": "Replace YAML file '{file}' and remove entries: {count}",
    "yaml.patch.set": "Set {path} in '{file}'",
    "yaml.patch.append": "Add to {path} in '{file}'",
    "yaml.patch.remove": "Remove {path} from '{file}'",
    "esphome_yaml.set": "Replace ESPHome device file '{file}'",
    "esphome_yaml.set.device": "Replace ESPHome device file '{file}' for {device} (entities: {count})",
    "esphome_yaml.archive": "Archive ESPHome device file '{file}'",
    "esphome_yaml.archive.device": "Archive ESPHome device file '{file}' for {device} (entities: {count})",
    "esphome.rename": "Rename ESPHome device {device} to {new_name}",
    "esphome.rename.services": "Rename ESPHome device {device} to {new_name} (actions: {count})",
    "esphome_secret.add": "Add ESPHome secret '{name}'",
    "esphome_secret.replace": "Replace the value of ESPHome secret '{name}'",
    "esphome_component.add": "Add {component} to ESPHome device file '{file}'",
    "esphome_component.add.device": "Add {component} to ESPHome device file '{file}' for {device} (entities: {count})",
    "esphome_automation.set": "Set automation {automation} in ESPHome device file '{file}'",
    "esphome_automation.set.device": "Set automation {automation} in ESPHome device file '{file}' for {device} (entities: {count})",
    "esphome_automation.delete": "Remove automation {automation} from ESPHome device file '{file}'",
    "esphome_automation.delete.device": "Remove automation {automation} from ESPHome device file '{file}' for {device} (entities: {count})",
    "esphome_device.create": "Create ESPHome device file '{file}' for new device {name}",
    "esphome_version.restore": "Restore ESPHome device file '{file}' to version {version}",
    "esphome_version.restore.device": "Restore ESPHome device file '{file}' for {device} to version {version} (entities: {count})",
    "core_config.set": "Change Home Assistant's core configuration: {fields}",
    "health_repair.recorder_exclude": "Stop recording {entity_id} in {file}",
    "health_repair.recorder_keep_days": "Keep {days} days of history instead of {previous_days} in {file}",
    "health_repair.group_prune": "Remove missing members from group {group} in {file} (members: {count})",
    "health_repair.trusted_networks_remove": "Remove the trusted networks sign-in from {file}",
    "health_repair.secret_move": "Move values in {file} to secrets.yaml (values: {count})",
    "health_repair.remote_code_remove": "Stop loading code from {url} in {file}",
    "health_repair.core_country": "Set Home Assistant's country to {value}",
    "health_repair.core_currency": "Set Home Assistant's currency to {value}",
    "health_repair.core_unit_system": "Use US customary units instead of imperial",
    "restore.dashboard_layout": "Restore the layout of dashboard '{label}'",
    "restore.dashboard_registry": "Restore the registry entry of dashboard '{label}'",
    "restore.dashboard_resource": "Restore dashboard resource {url}",
    "restore.energy": "Restore Energy dashboard preferences",
    "edit_energy_config.fallback": "Change the Energy dashboard configuration",
    # Blueprints. Create never reports consumers (a new blueprint has none).
    "blueprint.create": "Create {domain} blueprint '{rel}'",
    "blueprint.edit": "Replace {domain} blueprint '{rel}'",
    "blueprint.delete": "Delete {domain} blueprint '{rel}'",
    "blueprint.edit.consumers": "Replace {domain} blueprint '{rel}' (to be reloaded: {count})",
    "blueprint.delete.consumers": "Delete {domain} blueprint '{rel}' (still in use: {count})",
    # Entity registry.
    "set_entity": "Update registry metadata ({fields}) for {entity_id}",
    "set_entity.bulk": "Update registry metadata ({fields}) for entities in bulk ({count})",
    # Recorder statistics.
    "statistic.adjust_sum": "Adjust the statistics sum of {statistic_id}",
    "statistic.clear": "Delete the statistics of {statistic_id}",
    "statistic.set_unit": "Relabel the statistics unit of {statistic_id}",
    "delete_entity": "Delete the registry entry for {entity_id}",
    "delete_entity.bulk": "Delete the registry entries of entities in bulk ({count})",
    "set_device.bulk": "Update device registry metadata for devices in bulk ({count})",
    # Location registry.
    "location.create": "Create location {name}",
    "location.update": "Update location {name}",
    "location.delete": "Delete location {name}",
    "label.create": "Create label {name}",
    "label.update": "Update label {name}",
    "label.delete": "Delete label {name}",
    "category.create": "Create category {name}",
    "category.update": "Update category {name}",
    "category.delete": "Delete category {name}",
    # Device registry.
    "set_device": "Update device registry metadata ({fields}) for {device_id}",
    "remove_device": "Remove {device_id} from config entry {config_entry_id}",
    # Zigbee. The bare forms are the error paths, where no device resolved.
    "zigbee_permit": "Open the Zigbee network to new devices",
    "zigbee_permit.close": "Close the Zigbee network to new devices",
    "zigbee_permit.open": "Open the Zigbee network to new devices (seconds: {duration})",
    "zigbee_reconfigure": "Reconfigure a Zigbee device",
    "zigbee_reconfigure.device": "Reconfigure (re-interview) Zigbee device {label}",
    "zigbee_reconfigure.device.z2m": "Reconfigure Zigbee device {label}",
    "matter_reinterview": "Re-interview a Matter device",
    "matter_reinterview.device": "Re-interview Matter device {label}",
    "matter_topology": "Map the Matter network",
    "zwave_reinterview": "Re-interview a Z-Wave device",
    "zwave_reinterview.device": "Re-interview Z-Wave device {label}",
    "zwave_routes": "Rebuild a Z-Wave device's routes",
    "zwave_routes.device": "Rebuild the routes of Z-Wave device {label}",
    "zwave_remove_failed": "Remove a failed Z-Wave device",
    "zwave_remove_failed.device": "Remove failed Z-Wave device {label} from the network",
    "zwave_neighbors": "Map the Z-Wave network",
    "zigbee_remove": "Remove a Zigbee device",
    "zigbee_remove.device": "Remove Zigbee device {label} from the network",
    "zigbee_options": "Change Zigbee2MQTT device options",
    "zigbee_options.device": "Change Zigbee2MQTT options ({keys}) for {label}",
    "zigbee_property": "Change a Zigbee2MQTT exposed property",
    "zigbee_property.device": "Change Zigbee2MQTT property {property} for {label}",
    "zigbee_binding": "Change a Zigbee device binding",
    "zigbee_binding.devices.bind": "Bind Zigbee device {source} to {target}",
    "zigbee_binding.devices.unbind": "Unbind Zigbee device {source} from {target}",
    "zigbee_reporting": "Configure Zigbee attribute reporting",
    "zigbee_reporting.device": "Configure {cluster}.{attribute} reporting for {label}",
    "zigbee_group": "Change a Zigbee group",
    "zigbee_group.named.create": "Create Zigbee group {name}",
    "zigbee_group.named.add_members": "Add devices to Zigbee group {name}",
    "zigbee_group.named.remove_members": "Remove devices from Zigbee group {name}",
    "zigbee_group.named.delete": "Remove Zigbee group {name}",
    "zigbee_availability.enable": "Turn on Zigbee2MQTT offline reporting and restart it",
    "security_fix.revoke_key": "Revoke access key {name}",
    "security_fix.revoke_oauth": "Remove the OAuth sign-in of {name}",
    "security_fix.delete_token": "Delete the long-lived access token {name}",
    "security_fix.mesa_on": "Turn MESA on in Advisory mode",
    "security_fix.theme_reset.light": "Set the default theme back to Home Assistant's own instead of {name}",
    "security_fix.theme_reset.dark": "Clear the default dark theme {name}",
    "security_fix.app_protect": "Turn on protection mode for {name}",
    "thread_preferred": "Change the preferred Thread network",
    "thread_preferred.network": "Make {network} the preferred Thread network",
    "zigbee_topology": "Scan Zigbee topology",
    "zigbee_topology.backend": "Scan {backend} neighbor tables for a Zigbee map of the devices the access key can see",
    # System.
    "restart_ha": "Restart Home Assistant",
    "send_notification": "Send a notification to {target}",
    "config_entry.options": "Change {keys} on helper '{label}'",
    "integration.enable": "Enable integration {label}",
    "integration.disable": "Disable integration {label}",
    "integration.update": "Update integration {label}",
    "integration.reconfigure": "Reconfigure integration {label}",
    "integration.subentry.create": "Add {subject} to integration {label}",
    "integration.subentry.reconfigure": "Reconfigure {subject} of integration {label}",
    "integration.subentry.rename": "Rename {subject} of integration {label}",
    "repair.fix": "Fix repair: {label}",
    "integration.log_level": "Change integration log level for {label}",
    "integration.reload": "Reload integration {label}",
    "integration.remove": "Remove integration {label}",
    "create_backup": "Create backup",
    "create_backup.named": 'Create backup "{name}"',
    # ESPHome.
    "install_esphome_firmware": "Install ESPHome firmware on {label}",
    "install_esphome_firmware.jump": "Install ESPHome firmware on {label} (ESPHome version change: {jump})",
    # Dashboards. The card ops spell out the location rather than passing a
    # pre-joined "view N, section M" fragment, so word order stays translatable.
    "set_dashboard_config": "Set dashboard layout '{label}'",
    "dashboard.create": "Create dashboard '{label}'",
    "dashboard.edit": "Edit dashboard '{label}'",
    "dashboard.delete": "Delete dashboard '{label}'",
    "dashboard_resource.create": "Add dashboard resource {url}",
    "dashboard_resource.update": "Change dashboard resource {url}",
    "dashboard_resource.delete": "Remove dashboard resource {url}",
    "dashboard_card.add": "Add '{card_type}' to dashboard '{label}' (view {view_index})",
    "dashboard_card.add.section": "Add '{card_type}' to dashboard '{label}' (view {view_index}, section {section_index})",
    "dashboard_card.edit": "Replace card {card_index} on dashboard '{label}' (view {view_index})",
    "dashboard_card.edit.section": "Replace card {card_index} on dashboard '{label}' (view {view_index}, section {section_index})",
    "dashboard_card.delete": "Delete card {card_index} from dashboard '{label}' (view {view_index})",
    "dashboard_card.delete.section": "Delete card {card_index} from dashboard '{label}' (view {view_index}, section {section_index})",
    # Energy dashboard. Each names the human-visible thing, never the JSON path:
    # an operator reviewing these knows their appliances, not HA's prefs schema.
    "edit_energy_config.replace_statistic": "Energy: point '{label}' at {new_statistic} (was {old_statistic})",
    "edit_energy_config.add_device": "Energy: track '{label}' ({new_statistic}) as an individual device",
    "edit_energy_config.remove_device": "Energy: stop tracking '{label}' ({old_statistic})",
    "edit_energy_config.rename_device": "Energy: rename '{old_label}' to '{label}'",
    "edit_energy_config.remove_source": "Energy: remove the {source_type} source ({old_statistic})",
    "edit_energy_config.set_source.update": "Energy: update the {source_type} source ({fields})",
    "edit_energy_config.set_source.create": "Energy: add a {source_type} source ({fields})",
    "patch_dashboard.set": "Set {path} on dashboard '{label}'",
    "patch_dashboard.append": "Append to {path} on dashboard '{label}'",
    "patch_dashboard.remove": "Remove {path} from dashboard '{label}'",
    "patch_dashboard.multi": "Apply {count} changes to dashboard '{label}'",
    # Service calls and the native physical-gate tools.
    "call_service": "Call {domain}.{service}",
    "call_service.mesa": "Call {domain}.{service} (includes MESA confirmation)",
    "hass_turn.on": "Physical device control: turn on {names}",
    "hass_turn.off": "Physical device control: turn off {names}",
    "hass_turn.on.mesa": "Physical device control: turn on {names} (includes MESA confirmation)",
    "hass_turn.off.mesa": "Physical device control: turn off {names} (includes MESA confirmation)",
    "hass_set_position": "Set cover/valve position",
    "hass_set_position.mesa": "Set cover/valve position (includes MESA confirmation)",
    "hass_stop_moving": "Stop moving cover",
    "hass_stop_moving.mesa": "Stop moving cover (includes MESA confirmation)",
    "mesa_service": "MESA confirmation for {domain}.{service}",
    # Authoring.
    "create_automation": "Create automation '{alias}'",
    "edit_automation": "Edit automation '{automation_id}'",
    "delete_automation": "Delete automation '{automation_id}'",
    "create_script": "Create script '{script_id}'",
    "edit_script": "Edit script '{script_id}'",
    "delete_script": "Delete script '{script_id}'",
    "create_scene": "Create scene '{name}'",
    "edit_scene": "Edit scene '{scene_id}'",
    "delete_scene": "Delete scene '{scene_id}'",
    "create_helper": "Create {helper_type} helper '{name}'",
    "edit_helper": "Edit {helper_type} helper '{helper_id}'",
    "delete_helper": "Delete {helper_type} helper '{helper_id}'",
})

# Friendly approval-modal copy. Unlike diff summaries, these sentences are
# presentation only: the persisted English diff remains the audit record. Every
# known diff key gets a title and consequence so Summary never has to expose a
# technical path or rendered YAML. The generated catalog is the frontend API.
_APPROVAL_SUMMARY_TITLE_OVERRIDES = MappingProxyType({
    "set_entity.bulk": "Update entities in bulk ({count})",
    "delete_entity.bulk": "Delete entities in bulk ({count})",
    "set_device.bulk": "Update devices in bulk ({count})",
    "dashboard_card.add": "Add a card to dashboard '{label}'",
    "dashboard_card.add.section": "Add a card to dashboard '{label}'",
    "dashboard_card.edit": "Update a card on dashboard '{label}'",
    "dashboard_card.edit.section": "Update a card on dashboard '{label}'",
    "dashboard_card.delete": "Delete a card from dashboard '{label}'",
    "dashboard_card.delete.section": "Delete a card from dashboard '{label}'",
    "patch_dashboard.set": "Update dashboard '{label}'",
    "patch_dashboard.append": "Update dashboard '{label}'",
    "patch_dashboard.remove": "Update dashboard '{label}'",
    "patch_dashboard.multi": "Update dashboard '{label}'",
})

_APPROVAL_SUMMARY_BODIES = MappingProxyType({
    "configuration_recovery.restore": "A previous change could not be verified. Approve restores the saved configuration shown below. Reject keeps the current configuration. The original command will not be repeated.",
    "configuration_recovery.acknowledge": "A previous change could not be verified and cannot be safely restored here. Check this resource in Home Assistant, then Approve to accept its current state and unblock changes. Reject leaves changes blocked. The original command will not be repeated.",
    "restart_ha": "Home Assistant will be briefly unavailable while it restarts.",
    "restore.template_helper": "This will put back the Template helper configuration from the selected change. Compare it with the current configuration below.",
    "restore.blueprint": "This will put back the blueprint source from the selected change. Compare it with the current source below.",
    "restore.file": "This will put back the file from the selected change. Compare it with the current file below.",
    "restore.yaml_file": "This will put back the YAML file from the selected change. Compare it with the current file below.",
    "esphome_yaml.set": "This will replace the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_yaml.set.device": "This will replace the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_yaml.archive": "This will archive the device file in the Device Builder, where you can unarchive it. The device and its entities stay as they are.",
    "esphome_yaml.archive.device": "This will archive the device file in the Device Builder, where you can unarchive it. The device and its entities stay as they are.",
    "esphome.rename": "This will rename the device and install firmware with the new name. The device is briefly unavailable while it restarts.",
    "esphome.rename.services": "This will rename the device and install firmware with the new name. Anything that calls the device's actions under the old device name stops working until you change those calls.",
    "esphome_secret.add": "Type the value below. Approve sends it to the Device Builder, which adds it to the ESPHome secrets.yaml. Phoenix MCP does not save or show it.",
    "esphome_secret.replace": "Type the new value below. Approve sends it to the Device Builder, which replaces the current value in the ESPHome secrets.yaml. The current value cannot be restored.",
    "esphome_component.add": "This will add the component to the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_component.add.device": "This will add the component to the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_automation.set": "This will add or replace the automation in the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_automation.set.device": "This will add or replace the automation in the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_automation.delete": "This will remove the automation from the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_automation.delete.device": "This will remove the automation from the device file. The device keeps running its current firmware until you install the new one.",
    "esphome_device.create": "This will create a new device file in the Device Builder. Nothing is installed on any device.",
    "esphome_version.restore": "This will put back the device file from the selected version. The Device Builder keeps the current file in its history. The device keeps running its current firmware until you install the new one.",
    "esphome_version.restore.device": "This will put back the device file from the selected version. The Device Builder keeps the current file in its history. The device keeps running its current firmware until you install the new one.",
    "core_config.set": "This will change Home Assistant's core configuration. Anything that depends on the changed values, such as time triggers, sun and zone automations, displayed units, and number comparisons, uses the new values straight away. Changes keeps no copy of the old values.",
    "health_repair.recorder_exclude": "This will add the entity to the Recorder's excluded entities. Home Assistant stops recording it after it restarts. Rows already stored stay until they are purged.",
    "health_repair.recorder_keep_days": "This will shorten how long the Recorder keeps state history. After Home Assistant restarts, its nightly purge removes the older rows. Long-term statistics stay.",
    "health_repair.group_prune": "This will remove the entities that no longer exist from the group, then reload groups.",
    "health_repair.trusted_networks_remove": "This will remove the trusted networks sign-in. After Home Assistant restarts, devices that signed in from these networks without a password are asked to sign in.",
    "health_repair.secret_move": "This will move each value to secrets.yaml and refer to it with !secret. Review masks values that sign someone in, such as API keys and tokens, and shows the other values as written. This change cannot be restored from Changes.",
    "health_repair.remote_code_remove": "This will remove the address from the YAML that loads it. Home Assistant stops loading code from it after it restarts.",
    "health_repair.core_country": "Home Assistant's time zone points to {value}. Integrations that depend on the country use it straight away.",
    "health_repair.core_currency": "{value} is the current currency of Home Assistant's country. Energy costs use it straight away. Costs already recorded keep their old values.",
    "health_repair.core_unit_system": "Home Assistant already uses US customary units. This writes them into configuration.yaml and reloads the core configuration.",
    "file.create": "This will create the file shown below. Anyone who can reach Home Assistant can open a file under www/.",
    "file.write": "This will replace the file shown below. Anyone who can reach Home Assistant can open a file under www/.",
    "restore.dashboard_layout": "This will put back the dashboard layout from the selected change. Compare it with the current layout below.",
    "restore.dashboard_registry": "This will put back the dashboard's registry settings from the selected change. Compare them with the current settings below.",
    "restore.dashboard_resource": "This will put back the dashboard resource from the selected change. Every browser loads it when it opens a dashboard.",
    "restore.energy": "This will put back the Energy dashboard preferences from the selected change. Compare them with the current preferences below.",
    "send_notification": "This will send the message shown below to {target}.",
    "zigbee_reconfigure": "This will interview the Zigbee device again. It might be briefly unresponsive. Battery devices must be awake.",
    "zigbee_reconfigure.device": "This will interview {label} again. It might be briefly unresponsive. Battery devices must be awake.",
    "zigbee_reconfigure.device.z2m": "This will apply the bindings and reporting of {label} again. It might be briefly unresponsive. Battery devices must be awake.",
    "matter_reinterview": "This will read every attribute of the Matter device again. For a bridged device, the Matter server reads the bridge and every device on it again. A battery device answers when it next wakes.",
    "matter_reinterview.device": "This will read every attribute of {label} again. For a bridged device, the Matter server reads the bridge and every device on it again. A battery device answers when it next wakes.",
    "matter_topology": "This will ask every Matter device for its neighbors again. The Thread mesh is busier while it runs.",
    "zwave_reinterview": "This will interview the Z-Wave device again from the start. A battery device waits until it next wakes.",
    "zwave_reinterview.device": "This will interview {label} again from the start. A battery device waits until it next wakes.",
    "zwave_routes": "This will rebuild the Z-Wave device's routes. The device and its neighbors are busier while it runs.",
    "zwave_routes.device": "This will rebuild the routes of {label}. It and its neighbors are busier while it runs.",
    "zwave_remove_failed": "This will remove the failed Z-Wave device from the network. It must be paired again to come back.",
    "zwave_remove_failed.device": "This will remove {label} from the Z-Wave network. It must be paired again to come back.",
    "zwave_neighbors": "This will turn the Z-Wave radio off while Home Assistant reads the neighbors of every device. No Z-Wave device can be reached until the read finishes.",
    "zigbee_remove": "This will remove the Zigbee device from the network. The change cannot be undone from this approval.",
    "zigbee_remove.device": "This will remove {label} from the Zigbee network. The change cannot be undone from this approval.",
    "zigbee_options": "This will change Zigbee2MQTT device options. Review the proposed values below.",
    "zigbee_options.device": "This will change Zigbee2MQTT device options for {label}. Review the proposed values below.",
    "zigbee_property": "This will directly change a Zigbee2MQTT device property. Review the proposed value below.",
    "zigbee_property.device": "This will directly change property {property} for {label}. Review the proposed value below.",
    "zigbee_binding": "This will change direct control between two Zigbee devices. Review both devices and the selected clusters below.",
    "zigbee_binding.devices.bind": "This will let {source} control {target} directly over Zigbee. Review the exact relationship below.",
    "zigbee_binding.devices.unbind": "This will stop {source} controlling {target} directly over Zigbee. Review the exact relationship below.",
    "zigbee_reporting": "This will change how frequently a Zigbee device reports an attribute. Review the intervals below.",
    "zigbee_reporting.device": "This will change {cluster}.{attribute} reporting for {label}. Review the intervals below.",
    "zigbee_group": "This will change which devices are controlled together as a Zigbee group. Review the membership below.",
    "zigbee_group.named.create": "This will create Zigbee group {name}. Review its members below.",
    "zigbee_group.named.add_members": "This will add devices to Zigbee group {name}. Review the exact membership change below.",
    "zigbee_group.named.remove_members": "This will remove devices from Zigbee group {name}. Review the exact membership change below.",
    "zigbee_group.named.delete": "This will remove Zigbee group {name}. Its devices stay paired but are no longer controlled together.",
    "zigbee_availability.enable": "Zigbee2MQTT restarts to apply the setting. Zigbee devices cannot be reached for about a minute.",
    "security_fix.revoke_key": "Anything still using {name} stops working.",
    "security_fix.revoke_oauth": "{name} has to sign in again to use Phoenix.",
    "security_fix.delete_token": "Anything still using {name} can no longer reach Home Assistant.",
    "security_fix.mesa_on": "Phoenix checks device safety profiles again before agents act.",
    "security_fix.theme_reset.light": "Dashboards already show Home Assistant's own theme, because the stored one no longer exists. This stores Home Assistant's theme as the default.",
    "security_fix.theme_reset.dark": "Dark mode already uses Home Assistant's own theme, because the stored one no longer exists. This clears the stored dark theme.",
    "security_fix.app_protect": "{name} restarts if it is running. It can no longer use full hardware access, the Docker API, or the host's processes.",
    "thread_preferred": "New Thread devices will join the preferred network. Devices already on another Thread network stay there.",
    "thread_preferred.network": "New Thread devices will join {network}. Devices already on another Thread network stay there.",
    "zigbee_topology": "This actively queries Zigbee routers. The mesh might be less responsive while the scan runs.",
    "zigbee_topology.backend": "This actively queries Zigbee routers on {backend}. The mesh might be less responsive while the scan runs.",
    "integration.reload": "This will temporarily unload the {label} integration and set it up again.",
    "integration.reconfigure": (
        "Phoenix will submit agent-provided values to {label}'s Home Assistant reconfigure flow. "
        "The integration has not validated them yet. Phoenix does not support browser, OAuth, or "
        "asynchronous progress steps. Phoenix cannot roll this change back automatically."
    ),
    "integration.remove": "This will remove the {label} integration and its configuration from Home Assistant.",
    "integration.subentry.create": (
        "Phoenix will add {subject} to {label} through Home Assistant's own flow, using the "
        "values below, which the requesting agent supplied. If this subentry sets up an AI agent, "
        "its settings decide which Home Assistant tools and instructions that AI agent gets. "
        "Phoenix cannot roll this back."
    ),
    "integration.subentry.reconfigure": (
        "Phoenix will change {subject} of {label} through Home Assistant's own flow, using the "
        "values below, which the requesting agent supplied. If this subentry sets up an AI agent, "
        "its settings decide which Home Assistant tools and instructions that AI agent gets. "
        "Phoenix cannot roll this back."
    ),
    "repair.fix": (
        "Phoenix will run the integration's own fix for this repair, answering it with the agent's "
        "values below. The integration decides what the fix changes, and Phoenix cannot roll it back."
    ),
    "set_entity.bulk": "This will apply the same registry change to each entity listed below.",
    "delete_entity.bulk": "This will delete the registry entry of each entity listed below. An entity that its integration still provides might come back. An entity that no integration provides stays deleted.",
    "set_device.bulk": "This will apply each device's own registry change listed below.",
    "statistic.adjust_sum": "This will change the sum at the requested hour and every later sum by the same amount.",
    "statistic.clear": "This will delete every stored statistic for this entity. Phoenix keeps a copy of the hourly rows so they can be restored.",
    "statistic.set_unit": "This will give the stored values the entity's new unit without converting them.",
    "delete_entity": "This will delete the registry entry for {entity_id}. The entity might be recreated later by its integration.",
    "remove_device": "This will remove {device_id} from its integration. The device might need to be added again.",
    "install_esphome_firmware": "This will compile and install firmware on {label}. Do not disconnect the device during the update.",
    "install_esphome_firmware.jump": "This will change the ESPHome version, compile, and install firmware on {label}. Do not disconnect the device during the update.",
    "create_backup": "This will create a new backup of Home Assistant.",
    "create_backup.named": 'This will create a new backup named "{name}".',
    "create_calendar_event": "This will add the proposed event to the calendar.",
    "integration.log_level": "This will change the log level of the {label} integration in Home Assistant.",
    "blueprint.edit.consumers": "This will replace the source of the {domain} blueprint '{rel}'. Home Assistant reloads the automations or scripts built from it: {count}.",
    # Deletes that Changes or a safety copy can bring back. A restore has limits
    # (YAML tags, partial person and tag helpers, oversized blueprints), so these
    # say "usually" rather than promising it, and never call the delete permanent.
    "blueprint.delete": "This will delete the {domain} blueprint {rel}. You can usually restore it from Changes.",
    "blueprint.delete.consumers": "This will delete the {domain} blueprint {rel}. You can usually restore it from Changes. Automations or scripts built from it: {count}.",
    "dashboard.delete": "This will delete the dashboard {label}. Phoenix saves a safety copy of its settings and layout first.",
    "dashboard.create": "This will create a new dashboard in Home Assistant.",
    "dashboard.edit": "This will change the settings of dashboard '{label}'.",
    "dashboard_resource.create": "Every browser that opens a dashboard will load {url}. If its type is module, an administrator's browser also loads it when it opens the Phoenix MCP panel. A JavaScript file runs with the Home Assistant access of whoever loads it, so approve only a file you trust.",
    "dashboard_resource.update": "This will change a file that every browser loads when it opens a dashboard. If its type is module, an administrator's browser also loads it when it opens the Phoenix MCP panel. Compare the current and proposed file below.",
    "dashboard_resource.delete": "Dashboards will stop loading {url}. Cards that come from it will show an error until it is added back.",
    "dashboard_card.delete": "This will delete the selected card from {label}. You can restore the earlier layout from Changes.",
    "dashboard_card.delete.section": "This will delete the selected card from {label}. You can restore the earlier layout from Changes.",
    "delete_automation": "This will delete automation {automation_id}. You can usually restore it from Changes.",
    "delete_script": "This will delete script {script_id}. You can usually restore it from Changes.",
    "delete_scene": "This will delete scene {scene_id}. You can usually restore it from Changes.",
    "delete_helper": "This will delete helper {helper_id}. You can usually restore it from Changes.",
    # Changes refuses to recreate a deleted label, category or location.
    "category.delete": "This will delete category {name}. It cannot be restored from Changes.",
    "label.delete": "This will delete label {name}. It cannot be restored from Changes.",
    "location.delete": "This will delete location {name}. It cannot be restored from Changes.",
})

def _approval_summary_body(key: str) -> str:
    """Return concise consequence copy for one stable diff-summary key."""
    if key in _APPROVAL_SUMMARY_BODIES:
        return _APPROVAL_SUMMARY_BODIES[key]
    if key.startswith("yaml."):
        return "This will change Home Assistant's YAML configuration. Run a configuration check before you restart or reload."
    if key.startswith("integration."):
        return "This will change the {label} integration in Home Assistant."
    if key.startswith(("dashboard", "patch_dashboard", "edit_energy_config")):
        return "This will update the Home Assistant dashboard configuration."
    if key.startswith(("create_", "edit_", "set_", "patch_", "blueprint.", "location.", "label.", "category.")):
        return "This will apply the proposed configuration change."
    if key.startswith(("call_service", "mesa_service")):
        return "This will run the proposed Home Assistant action."
    if key.startswith(("hass_turn", "hass_set_position", "hass_stop_moving")):
        return "This will control the selected physical device or devices."
    if key.startswith("zigbee_permit"):
        return "This will change whether new devices can join the Zigbee network."
    if key.startswith(("delete_", "remove_")):
        return "This will remove the selected item. The change might not be reversible."
    return "This will apply the proposed action."

APPROVAL_SUMMARY_TEMPLATES: Mapping[str, str] = MappingProxyType({
    part_key: template
    for key, diff_title in DIFF_SUMMARY_TEMPLATES.items()
    for part_key, template in (
        (f"{key}.title", _APPROVAL_SUMMARY_TITLE_OVERRIDES.get(key, diff_title)),
        (f"{key}.body", _approval_summary_body(key)),
    )
})

APPROVAL_SUMMARY_UI: Mapping[str, str] = MappingProxyType({
    "action.optionalReason": "Optional reason",
    "action.reasonPlaceholder": "Optional: explain why this was rejected",
    "fallback.file.title": "Update {file}",
    "fallback.integration.title": "Update integration {label}",
    "fallback.item.title": "Update {label}",
    "fallback.service.title": "Run {label}",
    "fallback.unknown.title": "Review proposed action",
    "targets.exact": "This approval covers the entities listed below. Changed targets require a new request.",
    "targets.futureNative": "Home Assistant resolves future targets when this configuration runs. The members of a target might change. Phoenix does not check permissions or MESA on later runs.",
    "targets.dynamicAccessible": "Phoenix looks up the accessible devices again when the action runs, so the list might have changed.",
    "named.editAutomation.title": "Edit automation '{label}'",
    "named.removeDevice.title": "Remove {device} from {integration}",
    "named.removeDevice.body": "This will ask the {integration} integration to remove {device}. You might need to add the device again. Phoenix MCP cannot undo this action.",
    "named.removeDevice.unnamedTitle": "Remove device from {integration}",
    "named.removeDevice.unnamedBody": "This will ask the {integration} integration to remove the selected device. You might need to add the device again. Phoenix MCP cannot undo this action.",
    "named.removeDevice.integrationFallback": "its current integration",
    "named.kind.automation": "automation",
    "named.kind.script": "script",
    "named.kind.scene": "scene",
    "named.kind.helper": "helper",
    "named.kind.input_boolean": "input boolean helper",
    "named.kind.input_number": "number helper",
    "named.kind.input_text": "text helper",
    "named.kind.input_select": "dropdown helper",
    "named.kind.input_datetime": "date and time helper",
    "named.kind.input_button": "button helper",
    "named.kind.counter": "counter helper",
    "named.kind.timer": "timer helper",
    "named.kind.schedule": "schedule helper",
    "named.kind.zone": "zone helper",
    "named.kind.tag": "tag helper",
    "named.kind.person": "person helper",
    "named.resource.createTitle": "Create {kind} '{label}'",
    "named.resource.editTitle": "Edit {kind} '{label}'",
    "named.resource.deleteTitle": "Delete {kind} '{label}'",
    "named.resource.deleteUnnamedTitle": "Delete {kind}",
    "named.resource.createBody": "This will add {kind} '{label}' to Home Assistant. Review its configuration below.",
    "named.resource.editBody": "This will update {kind} '{label}'.",
    "named.resource.deleteBody": "This will delete {kind} '{label}'. You can usually restore it from Changes.",
    "named.resource.deleteUnnamedBody": "This will delete the selected {kind}. You can usually restore it from Changes.",
    "history.approved.body": "The request completed successfully.",
    "history.rejected.body": "The request was rejected and was not run.",
    "history.rejectedReason.body": "The request was rejected and was not run. Reason: {reason}",
    "history.expired.body": "The request expired and was not run.",
    "history.cancelled.body": "The request was cancelled and was not run.",
    "history.cancelledReason.body": "The request was cancelled and was not run. Reason: {reason}",
    "history.error.generic": "The action could not be completed. Request Details shows the full error under Result.",
    "history.error.integrationChanged": "The integration changed after approval. Review the current request details and try again.",
    "history.error.integrationDisabled": "The integration is disabled and cannot be reloaded.",
    "history.error.integrationLoggerChanged": "The integration's logging configuration changed after approval. Review the current request details and try again.",
    "history.error.integrationNotFound": "The integration no longer exists.",
    "history.error.integrationReloadFailed": "Home Assistant could not reload the integration.",
    "history.error.integrationReloadUnsupported": "This integration does not currently support reloading.",
    "history.error.integrationStateNotReloadable": "The integration is currently in state {state} and cannot be reloaded.",
    "history.failed.body": "The request was approved but did not complete. Error: {error}",
    "history.interrupted.body": "Execution was interrupted and the change might have been applied. Verify the current state before requesting it again.",
    "history.resolvedAt": "Resolved {time}",
})

# Version-record summaries, the Changes tab's one-line "what changed" text.
#
# Same contract and generator as DIFF_SUMMARY_TEMPLATES, for a change already applied. Types
# whose alias tells the story stay None. The card-op location joins the loc* parts with the
# panel's list separator: a coordinate list, not prose.
VERSION_SUMMARY_TEMPLATES: Mapping[str, str] = MappingProxyType({
    "cards": "cards: {count}",
    "cards.was": "cards: {count} (was {before})",
    "size": "{size}",
    "size.was": "{size} (was {before})",
    "entity.removed": "registry entry removed",
    "entity.changed": "changed: {fields}",
    "statistic.adjusted": "sum adjusted from {start}",
    "statistic.unit": "unit: {unit} (was {before})",
    "statistic.cleared": "statistics deleted (hourly rows kept: {rows})",
    "statistic.imported": "saved hourly rows imported: {rows}",
    "device.removed": "device registry entry removed",
    "device.changed": "changed: {fields}",
    "device.zigbee_options": "changed Zigbee2MQTT options: {keys}",
    "device.zigbee_property": "changed Zigbee2MQTT property: {property}",
    "device.zigbee_binding.bind": "added the Zigbee binding to {target}",
    "device.zigbee_binding.unbind": "removed the Zigbee binding to {target}",
    "device.zigbee_reporting": "configured Zigbee reporting: {cluster}.{attribute}",
    "device.zigbee_group.create": "created Zigbee group: {name}",
    "device.zigbee_group.add_members": "added to Zigbee group: {name}",
    "device.zigbee_group.remove_members": "removed from Zigbee group: {name}",
    "device.zigbee_group.delete": "removed Zigbee group: {name}",
    "config_entry.removed": "integration removed",
    "card.added": "added {subject} ({where})",
    "card.edited": "edited {subject} ({where})",
    "card.deleted": "deleted {subject} ({where})",
    "loc.view": "view {index}",
    "loc.section": "section {index}",
    "loc.card": "card {index}",
    "energy.sources": "sources: {count}, devices: {devices}",
    "config_entry.options": "reconfigured {subject}",
    "config_entry.reconfigure": "reconfigured {subject}",
    "config_subentry.create": "added {subject}",
    "config_subentry.reconfigure": "reconfigured {subject}",
    "config_subentry.rename": "renamed {subject} to {title}",
    "patch.set": "set {subject}",
    "patch.append": "appended to {subject}",
    "patch.remove": "removed {subject}",
    "patch.multi": "changes: {count}",
})

# Persistent-notification text, the only Phoenix strings HA itself renders
# outside the panel.
#
# Server-rendered and broadcast to every admin, so there is no per-viewer
# language to key off: these resolve against hass.config.language, the
# instance's own setting. Same {name} placeholder rule as the summary templates,
# and generated into the catalog by the same script.
NOTIFICATION_TEMPLATES: Mapping[str, str] = MappingProxyType({
    "approval.title": "Phoenix MCP",
    # The link label is inside the markdown, so it has to be part of the string;
    # the URL is substituted and must not be translated.
    "approval.message": "Access key '{access_key}' requested approval.\n\n[Review in Phoenix MCP]({url})",
    "approval.recovery_message": "Configuration recovery needs review: a previous change could not be verified.\n\n[Review in Phoenix MCP]({url})",
    "rate_limit.title": "Phoenix MCP Alert",
    "rate_limit.message": "Phoenix MCP: access key '{access_key}' has hit its rate limit.",
})

# The sentences the voice agent speaks when it declines a turn. Unlike a
# notification (one stored string shown to every admin, so it follows the
# SERVER language), these are spoken back to whoever is talking, so they
# resolve against the CONVERSATION's own language.
#
# `unavailable` deliberately does not say WHY. It covers the kill switch, an
# admin-disabled agent, and shutdown with one sentence, and the kill switch is
# a security control: naming it would announce the gateway's state to anyone
# within earshot of the satellite.
VOICE_TEMPLATES: Mapping[str, str] = MappingProxyType({
    "local_cancelled": "Cancelled.",
    "local_clarification": "Which target do you mean? {choices}. Reply with its number or exact entity ID, or say cancel. This choice expires in two minutes.",
    "local_clarification_expired": "That choice is no longer current. Repeat the full command.",
    "local_unauthorized": "This access key is no longer authorized.",
    "local_state_matched": "Home Assistant reports the requested state.",
    "local_state_unconfirmed": "Command sent. Home Assistant has not yet confirmed the requested state.",
    # {operation} is Home Assistant's own translated name of the service that ran, followed by HA's
    # words for its data when several operations share that service ("Mute/unmute media player (Muted: No)").
    "local_operation_matched": "Action: {operation}. Home Assistant reports the requested state.",
    "local_operation_unconfirmed": "Action sent: {operation}. Home Assistant has not yet confirmed the requested state.",
    "local_pending": "This command needs approval in the Phoenix MCP panel.",
    "local_review": "Review command",
    # Link label after a typed Assist reply that queued approvals (not spoken).
    "approval_link": "Approve in the Phoenix MCP panel",
    "local_failed": "Phoenix MCP could not complete this command.",
    "local_state": "{name}: {state}.",
    "local_state_unknown": "Unknown",
    "local_state_unavailable": "Unavailable",
    'local_summary_count': 'Entities exposed to Assist that I can access, with state {state}: {matched} of {total}. Unknown or unavailable: {unknown}.',
    'local_summary_total': 'Entities exposed to Assist that I can access: {total}. Unknown or unavailable: {unknown}.',
    'local_summary_breakdown': 'Entities exposed to Assist that I can access: {total}. {summary}.',

    "local_read_failed": "Phoenix MCP could not read the state.",
    "local_attribute_unavailable": "Home Assistant is not reporting a value for the requested property right now.",
    "unavailable": "The Phoenix MCP voice agent is currently unavailable.",
    "not_configured": "The Phoenix MCP voice agent is not fully configured.",
    "access_key_unavailable": "The Phoenix MCP voice agent's access key is no longer available.",
    "error": "Sorry, the Phoenix MCP voice agent hit an error.",
    # How a turn that did not finish cleanly is SPOKEN. The loop reports an
    # outcome code and each surface renders it from here, so a Chinese pipeline
    # does not hear the declines above translated and then an English sentence
    # the moment anything went wrong. {reason} is the provider's own error text
    # and stays in whatever language the provider produced: it is third-party
    # output and is not translated.
    "could_not_complete": "Sorry, I could not complete that.",
    "provider_unavailable": "Sorry, the language model could not answer right now.",
    "provider_slow": "Sorry, the language model is taking too long to answer. Try again in a moment.",
    "provider_rate_limit": "Sorry, the AI provider's rate limit was reached. Wait a minute, then try again.",
    "model_api_unsupported": "This model is not qualified for OpenCode Chat Completions. Choose a supported model.",
    "outcome_unknown": "This action might have run. Check Home Assistant and its approval history before trying it again. Open Needs Attention in Phoenix MCP.",
    "prior_action_unresolved": "This request was not executed because a previous action needs checking. Open Needs Attention in Phoenix MCP.",
    # Each style's spoken sentence. Only the wording changes: every one claims acceptance,
    # never that the device changed, and the four character voices exist only in English.
    'companion_accepted_direct': 'Home Assistant accepted the command for {names}.',
    'companion_accepted_warm': "Got it! Home Assistant accepted your command for {names}.",
    'companion_accepted_calm_guide': 'Okay. Home Assistant has accepted the command for {names}.',
    'companion_accepted_lively': 'Off it goes! Home Assistant accepted the command for {names}.',
    'companion_accepted_technical': 'Command receipt: accepted. Targets: {names}.',
    'companion_accepted_explanatory': 'Home Assistant accepted the command for {names}. How this worked: Phoenix ran a Home Assistant action on those devices.',
    'companion_accepted_sarcastic': 'Oh, thrilling. Home Assistant accepted the command for {names}. Try to contain your excitement.',
    'companion_accepted_caveman': 'Me send command. Home Assistant take command for {names}.',
    'companion_accepted_pirate': 'Arr! Home Assistant accepted yer command for {names}, matey.',
    'companion_accepted_butler': 'Very good. Home Assistant has accepted the command for {names}.',
    'companion_accepted_shakespearean': 'Hark! Home Assistant hath accepted thy command for {names}.',
    'companion_accepted_drama_queen': "Oh my goodness. Home Assistant... accepted your command for {names}. I'm shaking.",
    'companion_accepted_grumpy_teenager': 'Ugh, fine. Home Assistant accepted the command for {names}.',
    'companion_accepted_nature_documentary': 'And here, Home Assistant accepts the command for {names}. Remarkable.',
    'companion_accepted_starship_computer': 'Acknowledged. Command accepted by Home Assistant for {names}.',
    'companion_accepted_noir_detective': 'The command for {names} went in. Home Assistant took it without a word.',
    'companion_verified_short': 'Home Assistant reports the requested settings.',
    'companion_receipt_limit': 'A command receipt confirms acceptance, while the state check shows what Home Assistant reports, not physical proof.',
    'companion_group_targets': '{kind} in {area} ({count})',
    'companion_action_lights': 'lights',
    'companion_action_fans': 'fans',
    'companion_action_devices': 'devices',
    'companion_verification_progress': 'Devices Home Assistant reports with the requested settings: {count} of {total}.',
    'companion_unavailable_targets': 'Unavailable ({count}): {names}. Check in Home Assistant, and do not resend commands.',
    'companion_unverified_targets': 'Not verified ({count}): {names}. Check in Home Assistant, and do not resend commands.',
    'companion_count_direct': 'Matching {kind} in your permitted scope: {count}.',
    'companion_count_warm': "Here's what I found. Matching {kind} I can see: {count}.",
    'companion_count_calm_guide': 'I checked for you. Matching {kind} Phoenix can access: {count}. This only counts what Phoenix is allowed to see.',
    'companion_count_lively': 'Counted them all! Matching {kind} visible to Phoenix: {count}.',
    'companion_count_technical': "Matching {kind} within Phoenix's permitted scope, count: {count}.",
    'companion_count_explanatory': 'Matching {kind} in your permitted scope: {count}. How this worked: Phoenix counted only the entities this assistant can see.',
    'companion_count_sarcastic': "I counted, because what else would I do with my afternoon? Matching {kind} I'm allowed to see: {count}.",
    'companion_count_caveman': 'Me count {kind} me allowed see. Number: {count}.',
    'companion_count_pirate': "Arr, I tallied the {kind} on yer charts, matey. Count: {count}.",
    'companion_count_butler': 'I have taken the liberty of counting. Matching {kind} within your permitted scope: {count}.',
    'companion_count_shakespearean': 'Of {kind} within thy permitted realm, the tally: {count}.',
    'companion_count_drama_queen': 'Brace yourself. Matching {kind} I can see: {count}. I need a moment.',
    'companion_count_grumpy_teenager': 'Whatever. Matching {kind} I can see: {count}.',
    'companion_count_nature_documentary': 'In this habitat, the matching {kind} within our permitted view number: {count}.',
    'companion_count_starship_computer': 'Scan complete. Matching {kind} within permitted scope: {count}.',
    'companion_count_noir_detective': 'I ran the numbers like a tired cop. Matching {kind} on my beat: {count}.',
    # A character style's follow-up sentences (HOME_COMPANION_CHARACTER_TEMPLATES): each
    # says what the plain one says, never more.
    'companion_power_on_sarcastic': 'Turned on {names}. Truly, a historic moment.',
    'companion_power_off_sarcastic': 'Turned off {names}. The suspense was unbearable.',
    'companion_verified_sarcastic': 'And Home Assistant swears they are at the settings you asked for. Shocking.',
    'companion_count_groups_sarcastic': 'Fun fact nobody asked for: this counts Home Assistant entities, which may include groups.',
    'companion_count_scope_sarcastic': 'Naturally, I only counted what this assistant may see, so no, this is not the number of physical devices.',
    'companion_power_on_caveman': 'Me make {names} on. Ugg.',
    'companion_power_off_caveman': 'Me make {names} off. Ugg.',
    'companion_verified_caveman': 'Home Assistant say things now how you want. Good.',
    'companion_count_groups_caveman': 'Me count Home Assistant things. Some maybe groups.',
    'companion_count_scope_caveman': 'Me only count things me allowed see. Not same as real devices.',
    'companion_power_on_pirate': 'Aye, {names} be switched on, matey!',
    'companion_power_off_pirate': 'Aye, {names} be switched off, matey!',
    'companion_verified_pirate': 'Home Assistant reports they be set just as ye ordered, matey.',
    'companion_count_groups_pirate': 'Mind ye, this counts Home Assistant entities, and some may be groups.',
    'companion_count_scope_pirate': 'I only counted what this old sea dog be allowed to see, so it be not the tally of real devices.',
    'companion_power_on_butler': 'Very good. I have switched on {names}, as requested.',
    'companion_power_off_butler': 'Very good. I have switched off {names}, as requested.',
    'companion_verified_butler': 'Home Assistant reports them at the settings you requested.',
    'companion_count_groups_butler': 'I should mention that this counts Home Assistant entities, which may include groups.',
    'companion_count_scope_butler': 'If I may, only the entities this assistant may access were counted; this is not the number of physical devices.',
    'companion_power_on_shakespearean': 'Lo, I have turned on {names}.',
    'companion_power_off_shakespearean': 'Lo, I have turned off {names}.',
    'companion_verified_shakespearean': 'Home Assistant doth report them at the settings thou didst bid.',
    'companion_count_groups_shakespearean': 'Know that this counteth Home Assistant entities, and groups may lurk among them.',
    'companion_count_scope_shakespearean': "Only those entities this assistant may behold were counted; 'tis not the number of devices in truth.",
    'companion_power_on_drama_queen': '{names}... turned on. After everything we have been through.',
    'companion_power_off_drama_queen': '{names}... turned off. Just like that. Gone.',
    'companion_verified_drama_queen': "And Home Assistant says they're exactly how you wanted. I could cry.",
    'companion_count_groups_drama_queen': 'But wait, a twist: this counts Home Assistant entities, and some may be groups!',
    'companion_count_scope_drama_queen': "I only counted what I'm allowed to see, so this is not the number of physical devices. The heartbreak!",
    'companion_power_on_grumpy_teenager': 'Fine. Turned on {names}. Can I go now?',
    'companion_power_off_grumpy_teenager': 'Fine. Turned off {names}. Happy?',
    'companion_verified_grumpy_teenager': "And yeah, Home Assistant says they're set how you wanted. Happy now?",
    'companion_count_groups_grumpy_teenager': 'Also it counts Home Assistant entities, so some might be groups. Whatever.',
    'companion_count_scope_grumpy_teenager': "I literally only counted what I'm allowed to see, so it's not, like, the number of actual devices.",
    'companion_power_on_nature_documentary': 'Quietly, {names} turned on. A rare and beautiful sight.',
    'companion_power_off_nature_documentary': 'And now {names} turned off, and the habitat rests.',
    'companion_verified_nature_documentary': 'Observe: Home Assistant reports them settled at their commanded settings.',
    'companion_count_groups_nature_documentary': 'Among these Home Assistant entities, some may be groups, gathered together.',
    'companion_count_scope_nature_documentary': 'We observe only the entities this assistant may see; the true number of devices remains unknown.',
    'companion_power_on_starship_computer': 'Acknowledged. {names}: on.',
    'companion_power_off_starship_computer': 'Acknowledged. {names}: off.',
    'companion_verified_starship_computer': 'Status: Home Assistant reports commanded settings. All systems nominal.',
    'companion_count_groups_starship_computer': 'Note: count covers Home Assistant entities, which may include groups.',
    'companion_count_scope_starship_computer': 'Note: scan limited to entities this assistant may access. Physical device count not established.',
    'companion_power_on_noir_detective': "I turned on {names}. The shadows didn't like it.",
    'companion_power_off_noir_detective': 'I turned off {names}. Darkness settled back in, like it never left.',
    'companion_verified_noir_detective': "Home Assistant says they're set just the way you asked. In this town, that's rare.",
    'companion_count_groups_noir_detective': 'Thing is, these are Home Assistant entities. Some of them might be groups.',
    'companion_count_scope_noir_detective': "I only saw what I was allowed to see. The real number of devices? That's another story.",
    'companion_readings_sarcastic': 'Brace yourself for this riveting news. Home Assistant reports: {readings}.',
    'companion_readings_caveman': 'Me look. Home Assistant say: {readings}.',
    'companion_readings_pirate': 'Arr, the ship\'s log reads: {readings}.',
    'companion_readings_butler': 'If I may, Home Assistant reports: {readings}.',
    'companion_readings_shakespearean': 'Hark, Home Assistant doth report: {readings}.',
    'companion_readings_drama_queen': 'Are you sitting down? Home Assistant reports: {readings}.',
    'companion_readings_grumpy_teenager': 'Ugh, fine. Home Assistant says: {readings}.',
    'companion_readings_nature_documentary': 'We observe, quietly. Home Assistant reports: {readings}.',
    'companion_readings_starship_computer': 'Sensor readout. Home Assistant reports: {readings}.',
    'companion_readings_noir_detective': 'I asked around. Home Assistant talked: {readings}.',
    'companion_kind_light': 'light entities',
    'companion_kind_fan': 'fan entities',
    'companion_kind_sensor': 'sensor entities',
    'companion_kind_other': 'entities',
    'companion_count_groups': 'This counts Home Assistant entities, which might include groups.',
    'companion_count_scope': 'Only matching entities this assistant can access are counted. This does not establish the number of physical devices.',
    'companion_power_on': 'Turned on {names}.',
    'companion_power_off': 'Turned off {names}.',
    "companion_readings": "Home Assistant reports: {readings}.",
    "companion_clarify": "Try again with the complete request: what to do, which device or room, and any restrictions. Do not reply with only a device name.",
    "companion_candidates": "Matches include: {names}.",
    "companion_accepted": "Home Assistant accepted the device commands.",
    "companion_partial": "Some device commands were accepted, but other commands were refused or could not be confirmed.",
    "companion_targets": "Devices: {names}.",
    "companion_verified": "Home Assistant reports the accepted devices at the requested settings.",
    "companion_unverified": "The final device states were not verified. Check them in Home Assistant, and do not resend commands just because confirmation is missing.",
    "companion_refused": "The requested command was refused or could not be confirmed. Check the device state and this assistant's permissions before deciding what to do next.",
    "companion_read_failed": "The lookup did not finish. No device command was attempted. Try again with the complete request.",
    "companion_rate_limit": "The AI provider's rate limit was reached, so the lookup did not finish. No device command was attempted. Wait a minute, then try again with the complete request.",
    "companion_limit": "Phoenix reached an information limit before finishing. No device command was attempted. Keep the same requested scope when trying again. If this repeats, ask the administrator to review the request limits.",
    "companion_steps": "Phoenix reached its step limit before finishing. No device command was attempted. Try again with the same complete request.",
    "companion_busy": "Another request is still running. This request did not start. Wait for the earlier result before sending a complete new request.",
    "companion_no_match": "No accessible device matched the lookup. This does not establish whether the name, filters, or permissions caused it. Check those details and try again with the complete request. No device command was attempted.",
    "output_limit": "Sorry, the model produced too much output, so I stopped.",
    "out_of_steps": "Sorry, I ran out of steps before finishing that.",
    "focus_declined": (
        "This conversation is in Home-focused mode, so I can only help with requests "
        "about your home and Home Assistant."
    ),
    # Appended after a real answer, so it is a follow-on sentence, not a reply.
    "answer_truncated": "I had to stop before finishing.",
})
