---
{ "id": "topic.approvalOnAllow", "title": "What Always Needs Approval", "parent": "window.capabilities", "order": 1, "keywords": ["approval", "review", "Allow", "always confirm", "held"], "sectionKeywords": { "automations": ["blueprint", "templated action", "host", "camera snapshot", "script"], "dashboards": ["custom card", "template", "Lovelace", "picture", "data link"], "updates": ["release notes", "update", "install"], "notify": ["legacy notify", "notification"], "integrations": ["subentry", "repair"], "yaml": ["shell_command", "command_line", "rest_command", "panel_custom", "home location", "core settings", "Pro"], "esphome": ["external_components", "device file", "library", "remote package", "includes", "Pro"] } }
---
A capability set to {{label:caps.modeAllow}} lets the agent use its tools without asking. The changes on this page still wait in [{{label:shell.tabApprovals}}](guide:workspace.approvals) until you decide, even on {{label:caps.modeAllow}}.

Related: [{{label:caps.modeDeny}}, {{label:caps.modeAllow}}, and {{label:caps.modeConfirm}}](guide:window.capabilities#modes), [How an approval works](guide:topic.approvalLifecycle)

## Automations, scripts, and blueprints {#automations}

Even on {{label:caps.modeAllow}}, a change to an automation, script, or blueprint that adds any of these needs your approval:

- A templated action name
- A restart, stop, or update
- A change to the home location or the default log level
- An action that saves a file on the Home Assistant host, such as a camera snapshot, a Blink clip, or a Downloader or Telegram download
- A change to the file that a Local File camera shows
- A shell command, Python script, Pyscript, REST command, or Supervisor action

A change to an automation or script also needs your approval if it adds any of these:

- A blueprint
- An action whose target is a template or `all`
- Steps that Phoenix can't read, such as steps in an included file

When an agent saves a blueprint, Phoenix doesn't look for these or apply [guardrails](guide:window.guardrails#which-rule). It does both when the agent saves an automation or script made from that blueprint.

Related: [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write), [{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write), [{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

## Dashboards {#dashboards}

Cards run with the access of whoever opens the dashboard. So even on {{label:caps.modeAllow}}, a change waits for your approval if it does any of these:

- Adds a template
- Adds or changes a custom card
- Adds a picture or link from another site
- Adds a script or data link, except a card setting that holds only an embedded PNG, JPEG, GIF, or WebP picture

If the agent restores an earlier layout that brings back such a card, the restore waits for your approval too. So does making an administrator-only dashboard visible to everyone.

A custom card already on the dashboard and left unchanged doesn't count. Built-in cards without any of these follow the mode you set.

Related: [{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)

## Updates {#updates}

Every update needs your approval, even when [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart) is set to {{label:caps.modeAllow}}.

The approval request shows the update's release notes, or a link to them, as Home Assistant's install dialog does. With Home Assistant 2026.12 or later, it also shows any steps the integration asks for before installing, such as waking a sleeping battery device.

Beside each release link, the request names the website the link opens. Phoenix shows a link only if it's an ordinary web address.

## Legacy notify actions {#notify}

A legacy notify action other than a phone's always needs your approval, even when [{{label:caps.cap_notify.label}}](guide:window.capabilities#notify) is set to {{label:caps.modeAllow}}. Such an action has no entity, and it might pass the message to a command or a web address.

## Integration settings {#integrations}

With [{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure), subentry settings and repair fixes always need your approval, even on {{label:caps.modeAllow}}.

## YAML files {{pro}} {#yaml}

With [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write), a change that adds an item from either [list for automations](guide:#automations) needs your approval, even on {{label:caps.modeAllow}}. So does a change that adds or edits any of these:

- A `shell_command`, `command_line`, `rest_command`, `python_script`, `pyscript`, `hassio`, or `panel_custom` entry, which runs code or sends requests
- The home's name, location, time zone, country, currency, language, or units, or its internal or external address
- An integration that shares your home with another system, such as `homekit`, `google_assistant`, `prometheus`, `mqtt_statestream`, or `emulated_hue`
- The Recorder's database address, `db_url`
- A filter that picks entities by domain or pattern, except for the Recorder, history, and logbook
- A template whose entities Phoenix can't read
- A database query
- An entity named through `!secret`

## ESPHome device files {{pro}} {#esphome}

With [{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write), a change that adds any of these to a device file needs your approval, even on {{label:caps.modeAllow}}:

- Code from outside the file, such as an external component, a remote package, a library, an included source file, or a `dashboard_import` address
- A source, version, or component for the build framework, or a PlatformIO option
- A script for the device's web page
- An action that the device runs in Home Assistant
- An option whose name or entity Phoenix can't work out from the file

Storing a value in the ESPHome `secrets.yaml` always needs your approval too, because you enter the value when you approve.
