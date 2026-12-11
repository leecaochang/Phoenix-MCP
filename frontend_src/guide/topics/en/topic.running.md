---
{ "id": "topic.running", "title": "Running Phoenix", "parent": "topic.about", "order": 50, "keywords": ["operations", "day to day", "monitor", "automate"], "sectionKeywords": { "sensors": ["sensor", "telemetry", "Request Count", "Denied Count", "Rate Limit Hits", "Last Access", "Expires In", "Status", "entity ID", "device", "statistics"], "events": ["event", "automation trigger", "phoenix_mcp_access_key_revoked", "phoenix_mcp_access_key_rotated", "phoenix_mcp_access_key_expired", "phoenix_mcp_rate_limited", "event data"], "approval-events": ["phoenix_mcp_approval_requested", "phoenix_mcp_approval_resolved", "phoenix_mcp_approval_claimed", "phoenix_mcp_config_changed", "phone notification", "mobile app", "notify approval"], "rule-events": ["phoenix_mcp_rule_blocked", "guardrail", "rule_applied"], "notifications": ["notification_id", "persistent notification", "dismiss"], "storage": [".storage", "files", "backup", "phoenix_mcp_audit", "phoenix_mcp_conversations"] }, "covers": ["custom_components/phoenix_mcp/sensor.py", "custom_components/phoenix_mcp/approvals.py", "custom_components/phoenix_mcp/helpers.py", "custom_components/phoenix_mcp/admin/settings.py", "custom_components/phoenix_mcp/tool_common.py", "custom_components/phoenix_mcp/const.py"] }
---
Phoenix adds sensors for each access key, fires Home Assistant events, and shows notifications, so you can monitor it and build automations around it.

## Sensors for each key {#sensors}

Each active access key appears in Home Assistant as a device, named "Phoenix MCP Access key:" followed by the key's name. It has six diagnostic sensors:

- Status: reads active while the key works. When it expires or you revoke it, Phoenix removes its sensors, so use an [event](guide:#events) to react.
- Request count: requests made with the key, from any app or from Phoenix itself.
- Denied count: requests refused by a capability, permissions, or a guardrail, or aimed at something that doesn't exist.
- Rate limit hits: requests Phoenix refused because of the rate limit.
- Last access: when an external app last sent a request, to the minute. {{label:agentchat.title}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, and Assist don't change it.
- Expires in: days until the key expires, or unknown if it never does.

Each sensor's entity ID starts with `sensor.phoenix_mcp_access_key_`, followed by the key name and the sensor name. The IDs stay in English whatever your language. For a key named `my_access_key`, they are:

```text
sensor.phoenix_mcp_access_key_my_access_key_status
sensor.phoenix_mcp_access_key_my_access_key_request_count
sensor.phoenix_mcp_access_key_my_access_key_denied_count
sensor.phoenix_mcp_access_key_my_access_key_rate_limit_hits
sensor.phoenix_mcp_access_key_my_access_key_last_access
sensor.phoenix_mcp_access_key_my_access_key_expires_in
```

The three counts start again from 0 when Home Assistant restarts or Phoenix reloads. They keep counting when logging is off.

Renaming a key renames its device but keeps the entity IDs. When a key is revoked or expires, or when you delete core data, Phoenix removes the device, its sensors, and their statistics.

Agents can never read these sensors, even with pass-through.

## Events for automations {#events}

Phoenix fires these events on Home Assistant's event bus. Use them as automation triggers, for example to send a message when a key expires. Every timestamp is in UTC.

- `phoenix_mcp_access_key_revoked`: you revoked a key. Data: `access_key_id`, `access_key_name`, `revoked_by`, `timestamp`.
- `phoenix_mcp_access_key_rotated`: you rotated a key. Data: `access_key_id`, `access_key_name`, `rotated_by`, `timestamp`.
- `phoenix_mcp_access_key_expired`: a key passed its expiry and was archived. Data: `access_key_id`, `access_key_name`, `timestamp`.
- `phoenix_mcp_rate_limited`: a key hit its rate limit, at most once a minute per key. Data: `access_key_id`, `access_key_name`, `timestamp`.

Phoenix doesn't fire revoked or expired events for keys removed when you delete core data or remove the integration.

### Approvals and changes {#approval-events}

- `phoenix_mcp_approval_requested`: a request is waiting for approval. Data: `approval_id`, `access_key_id`, `access_key_name`, `tool_name`, `cap_name`, `review_url`, `expires_at`, `timestamp`.
- `phoenix_mcp_approval_resolved`: a request reached its final status. Data: `approval_id`, `access_key_id`, `access_key_name`, `tool_name`, `status`, `closure_reason`, `approved_by_user_id`, `timestamp`.
- `phoenix_mcp_approval_claimed`: an approved request started running (`claimed` true), or was released after a failed start (`claimed` false). Data: `approval_id`, `claimed`, `timestamp`.
- `phoenix_mcp_config_changed`: a change was recorded in {{label:shell.tabChanges}}. Data: `resource_type`, `resource_id`, `action`.

A `status` of `approved` means you approved it, not that the action worked. A configuration recovery review uses the access key ID `__configuration_recovery__`.

To get a phone notification that opens the request, use an automation like this one. Replace `notify.mobile_app_your_device` with your phone's notify action. The condition checks that the link leads to this request's review page.

```yaml
alias: Phoenix approval notifications
triggers:
  - trigger: event
    event_type: phoenix_mcp_approval_requested
conditions:
  - condition: template
    value_template: >-
      {% set path = trigger.event.data.get('review_url', '') %}
      {{ path is string and
         path | regex_match('^/phoenix-mcp/approvals/appr_[0-9a-f]{16}$') and
         path == '/phoenix-mcp/approvals/' ~ trigger.event.data.get('approval_id', '') }}
actions:
  - action: notify.mobile_app_your_device
    data:
      title: Phoenix MCP approval
      message: Review the pending request in Phoenix MCP.
      data:
        tag: "phoenix_approval_{{ trigger.event.data.approval_id }}"
        url: "{{ trigger.event.data.review_url }}"
        clickAction: "{{ trigger.event.data.review_url }}"
mode: queued
```

Related: [How an Approval Works](guide:topic.approvalLifecycle), [Safety copies](guide:topic.configurationHistory#recovery)

### Guardrails {#rule-events}

- `phoenix_mcp_rule_blocked`: a guardrail refused an action. Phoenix fires one event for each refused entity in a request. Data: `access_key_id`, `access_key_name`, `entity_id`, `rule_applied`, `timestamp`.

`rule_applied` is `rule:hide` or `rule:read_only` for the guardrail that applies to the entity, or `rule:confirm_unbound` for a {{label:rules.modeConfirm}} entity with no registry entry. For a device or integration with no entities, it is `rule:unresolved_device` or `rule:unresolved_config_entry`, and `entity_id` holds the device ID or the integration's entry ID.

When an action targets something that controls other entities, such as a group, scene, script, or helper, `entity_id` names that target. `rule_applied` can then come from an entity it controls.

## Notifications {#notifications}

Phoenix can show Home Assistant notifications, which an automation can also dismiss:

- [{{label:settings.notifyRateLimitLabel}}](guide:window.settingsLogs#notify-rate-limit) uses the ID `phoenix_mcp_rate_limit_` followed by the key's ID. Phoenix dismisses it when the key is revoked or expires.
- [{{label:settings.notifyApprovalLabel}}](guide:window.settingsLogs#notify-approval) uses the ID `phoenix_mcp_approval_` followed by the approval's ID. Phoenix dismisses it when the request is resolved.

## Where Phoenix keeps its data {#storage}

Phoenix keeps its data in Home Assistant's `.storage` folder, in files whose names start with `phoenix_mcp`. They hold the access keys, settings, AI provider accounts, OAuth sign-ins, guardrails, audit log, {{label:conversations.title}}, change history, safety copies, and routing statistics.

The {{label:settings.healthLabel}} also keeps data there: results, settings, exclusions, ignored findings, {{label:health.placesTitle}}, and any current Health access. The location data that the Security Checkup downloads goes in `.cache/phoenix_mcp` in the configuration folder instead.

Home Assistant backups include the `.storage` files, so treat backups as secret.

Related: [What's stored where](guide:topic.security#stored), [Removing Phoenix completely](guide:topic.security#removing)
