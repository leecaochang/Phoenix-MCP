---
{ "id": "topic.passThrough", "title": "What Pass-Through Opens", "parent": "window.accessKeys", "order": 2, "keywords": ["pass-through", "unrestricted", "full access", "scoped"], "covers": ["custom_components/phoenix_mcp/capability.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/policy_engine.py"] }
---
A pass-through key skips the {{label:accessKeys.permissionsTree}}. It can read and control every entity except Phoenix's own entities and those that [guardrails](guide:workspace.guardrails) restrict. Use it only for an agent you trust with your whole home.

## What it turns on {#allows}

Pass-through also turns on these capabilities. While it's on, each counts as {{label:caps.modeAllow}}, even if you set it to {{label:caps.modeDeny}}, and none offers {{label:caps.modeConfirm}}:

- {{label:caps.cap_config_read.label}}, {{label:caps.cap_template_render.label}}, {{label:caps.cap_search.label}}, and {{label:caps.cap_registry_read.label}}
- {{label:caps.cap_traces.label}}, {{label:caps.cap_diagnostics.label}}, {{label:caps.cap_broadcast.label}}, and {{label:caps.cap_service_response.label}}

{{label:caps.cap_diagnostics.label}} and {{label:caps.cap_service_response.label}} can expose sensitive details about your system.

## What stays in your control {#keeps}

Every other capability keeps its own setting, including {{label:caps.cap_physical_control.label}}, {{label:caps.cap_restart.label}}, {{label:caps.cap_notify.label}}, {{label:caps.cap_camera_read.label}}, {{label:caps.cap_log_read.label}}, {{label:caps.cap_filesystem.label}}, {{label:caps.cap_esphome_yaml.label}}, and every configuration change. A capability set to {{label:caps.modeConfirm}} still asks for your approval.

Locks, alarm panels, covers, and valves still need {{label:caps.cap_physical_control.label}}. Phoenix still removes sensitive attributes, such as camera stream addresses.

## Narrowing it {#limit}

To narrow a pass-through key to what you expose to Assist, turn on **{{label:accessKeys.assistExposureLabel}}** in [{{label:workspace.keySettings}}](guide:window.keySettings#assist-exposure). {{label:personas.home_companion.label}} keys can't use pass-through.

## Turning it off {#off}

Select **{{label:accessKeys.switchToScoped}}** in the [{{label:accessKeys.permissionsTree}}](guide:window.permissions#pass-through) window. The key uses its saved tree again. If the tree has no grants, the key can't reach any entities, so grant what the agent still needs in the tree.
