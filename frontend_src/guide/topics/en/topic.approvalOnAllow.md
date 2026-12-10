---
{ "id": "topic.approvalOnAllow", "title": "What Always Needs Approval", "parent": "window.capabilities", "order": 1, "keywords": ["approval", "review", "Allow", "always confirm", "held"], "sectionKeywords": { "automations": ["blueprint", "templated action", "host", "camera snapshot", "script"], "dashboards": ["custom card", "template", "Lovelace", "picture", "data link"], "updates": ["release notes", "update", "install"], "notify": ["legacy notify", "notification"], "integrations": ["subentry", "repair"], "yaml": ["shell_command", "command_line", "rest_command", "Pro"] } }
---
A capability set to {{label:caps.modeAllow}} lets the agent use its tools without asking. The changes on this page still wait in [{{label:shell.tabApprovals}}](guide:workspace.approvals) until you decide, even on {{label:caps.modeAllow}}.

Related: [{{label:caps.modeDeny}}, {{label:caps.modeAllow}}, and {{label:caps.modeConfirm}}](guide:window.capabilities#modes), [How an approval works](guide:topic.approvalLifecycle)

## Automations, scripts, and blueprints {#automations}

Even on {{label:caps.modeAllow}}, a change to an automation, script, or blueprint that adds any of these needs your approval:

- A blueprint
- A templated action name
- An action whose target is a template or `all`
- Steps that Phoenix can't read, such as steps in an included file
- A restart, stop, or update
- A change to the home location or the default log level
- A camera snapshot, camera recording, or image snapshot saved to a file
- A shell command, Python script, Pyscript, REST command, or Supervisor action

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

With [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write), a change that adds an item from the [list for automations](guide:#automations) needs your approval, even on {{label:caps.modeAllow}}. A new or changed shell command, command line, or REST command also needs your approval. These run commands or send requests from the Home Assistant host.
