---
{ "id": "topic.adminApiApprovals", "title": "Approval and Change Endpoints", "parent": "topic.adminApi", "order": 20, "keywords": ["approvals API", "approve", "reject", "cancel", "versions", "rollback", "undo", "recovery", "Needs Attention", "card catalog"], "sectionKeywords": { "approvals": ["pending", "approval_id", "PendingApproval"], "list-approvals": ["in_progress", "status filter", "access_key_id"], "approve": ["approvalExecutionInterrupted", "approvalProcessing", "killSwitchEngaged", "approvalCapabilityDenied", "approvalAccessKeyInactive", "execution_failed", "refused_before_write"], "batch-approve": ["approval_ids", "continue_on_failure", "failures", "batch", "applied", "remaining", "approve all"], "reject": ["reason", "closure_reason"], "cancel": ["DELETE", "admin_cancelled"], "claims": ["phoenix_mcp_approval_claimed", "phoenix_mcp_approval_resolved", "claim", "event"], "history": ["versions", "resource_type", "resource_id", "truncated"], "read-version": ["restore_refusals", "restore_active_content", "yaml_tags", "audit_only", "template_incompatible", "entity_missing"], "restore-version": ["expected_latest_id", "stale_version", "restore_unverified", "rollback", "side"], "attention": ["attention", "unknown outcome", "checked_outcome", "calendar"], "recovery": ["config-recovery", "safety copy", "snapshot", "phase"], "recovery-action": ["inspect", "reviewed", "delete", "recoveryBlocked"], "recovery-restore": ["isError", "recoveryManualOnly", "zigbee"], "card-catalog": ["custom cards", "harvest", "resource_fingerprint", "stub_config"] }, "covers": ["custom_components/phoenix_mcp/admin/approvals.py", "custom_components/phoenix_mcp/approvals.py", "custom_components/phoenix_mcp/config_recovery.py"] }
---
Use these endpoints for approvals, configuration history, recovery records, {{label:attention.title}}, and the dashboard card catalog. For signing in, the error body, and request bodies, see [Admin API](guide:topic.adminApi).

Related: [Errors](guide:topic.adminApi#errors), [Request bodies](guide:topic.adminApi#bodies), [How an Approval Works](guide:topic.approvalLifecycle), [What Changes Records](guide:topic.configurationHistory)

## Approvals {#approvals}

```
GET    /api/phoenix-mcp/admin/approvals
GET    /api/phoenix-mcp/admin/approvals/{approval_id}
DELETE /api/phoenix-mcp/admin/approvals/{approval_id}
POST   /api/phoenix-mcp/admin/approvals/{approval_id}/approve
POST   /api/phoenix-mcp/admin/approvals/batch/approve
POST   /api/phoenix-mcp/admin/approvals/{approval_id}/reject
```

Use these to review, approve, reject, or cancel the actions agents are waiting on. The endpoints for one approval answer with this approval record:

| Field | Notes |
|---|---|
| `id` | The approval ID. |
| `access_key_id`, `access_key_name` | The access key that asked. |
| `tool_name`, `cap_name` | The tool held for approval and the capability it needs. |
| `args` | The tool's arguments as the agent sent them. Access keys, tokens, and other values that sign someone in show as `<redacted>`, as does every argument whose name starts with `_`. |
| `diff` | The proposed change. Its guardrail reasons name every entity, including ones the key can't read. |
| `status` | `pending`, `approved`, `rejected`, `failed`, `expired`, or `cancelled`. |
| `created_at`, `expires_at`, `resolved_at` | When it was asked, when it expires, and when it ended. |
| `approved_by_user_id`, `approved_at` | Who approved it, and when. |
| `closure_reason` | Why it ended without running, or why its run failed. See the list after this table. |
| `result` | The tool's result after approval, as `{ tool_result, outcome }`. `tool_result` is what the agent reads. A restart that ended Phoenix before it could save the result has `{ "restarted": true }` instead. |
| `request_id`, `client_ip` | The agent request that asked. |
| `oauth_app` | `name` and `host` of the app whose OAuth sign-in asked, or `null` for a request sent with the key itself. |
| `provider`, `model` | The provider type and model of the Phoenix AI model that asked, or `null` for any other request. |
| `household_request`, `ha_user_id` | `household_request` is `true` when {{label:settings.assistCard}}, the {{label:settings.voiceCard}}, or {{label:settings.aiTaskCard}} sent the request. `ha_user_id` is the Home Assistant user behind it, the administrator behind a {{label:settings.healthLabel}} fix, or `null`. |
| `plan_id` | Shared by {{label:settings.healthLabel}} fixes that one agent turn proposed, or `null`. |
| `execution_started_at` | When the approved action started running. |

`closure_reason` is your own reason for a rejection, or one of these values:

```text
access_key_inactive        capability_denied
kill_switch                admin_cancelled
access_key_revoked         access_key_expired
phoenix_mcp_data_wiped     execution_interrupted
execution_failed           agent_chat_ended
agent_chat_wait_timed_out  integration_removed
recovery_review_replaced   phoenix_mcp_restarted
access_key_rotated         oauth_sign_in_removed
oauth_turned_off           oauth_sign_in_ended
health_grant_ended         health_finding_closed
health_disabled            health_grant_ending
approval_format_incompatible
```

About an hour after an approval ends, Phoenix empties `args` and `diff` and sets `result` to `null`. If `closure_reason` is `execution_interrupted`, Phoenix keeps them for seven days.

Related: [Approvals](guide:window.approvals), [How it can end](guide:topic.approvalLifecycle#outcomes)

### List approvals {#list-approvals}

Lists approvals, newest first.

| Field | Type | Notes |
|---|---|---|
| `status` | query, string | Only approvals with exactly this status. An unknown value returns an empty list. |
| `access_key_id` | query, string | Only approvals from this access key. |
| `limit` | query, integer | Default 50, at most 500. A larger value counts as 500. |
| `offset` | query, integer | Default 0. |

The response is `{ approvals, total, in_progress, limit, offset }`, and each item in `approvals` is the record plus `in_progress`.

That flag is `true` while Phoenix carries out the approved action. If the action never reports back, the flag stays `true` until Phoenix closes the approval. Don't act on an approval with `in_progress: true`, even if its status is still `pending`.

The top-level `in_progress` counts how many of the `total` approvals are already running. With `status=pending`, `total` minus that number is the {{label:shell.tabApprovals}} count on the toolbar. A request leaves that count as soon as you approve it.

Errors: the paging errors in [Request bodies](guide:topic.adminApi#bodies).

### Read one approval {#read-approval}

Returns the approval record plus `in_progress`, as in [List approvals](guide:#list-approvals).

An approval that was approved, rejected, or cancelled, or that failed, also has `agent_outcome`, the text the agent gets about the decision.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.approvalNotFound` | No approval has this ID. |

### Approve {#approve}

Approves a pending request and runs the held action as the agent asked. The body is optional. Send `{ "secret_value": "..." }` only for a request whose `diff` has `approver_input`. Phoenix passes the value to that one run and never stores or returns it. A batch can't approve such a request.

Phoenix checks the approval in the order of the error table. Before it runs anything, it saves `execution_started_at` to disk. The rows after `approvalRecordFailed` cover what can go wrong after that.

If a run reaches the action and never reports back, `execution_started_at` stays set. Until Phoenix closes the approval, every later approve, reject, or cancel call answers `409`.

If the client disconnects, the action still finishes. Read the outcome from the record or the `phoenix_mcp_approval_resolved` event.

Recovery reviews, and approvals whose `cap_name` is `rule_confirm`, skip the capability check. Recovery reviews skip the kill switch check too. When a `rule_confirm` approval runs, the action still needs its capability, so it fails if that capability is now {{label:caps.modeDeny}}.

The response is `200` with the updated record:

- `status: "approved"` when the action ran, or was still running when Phoenix stopped waiting for it.
- `status: "failed"` with `closure_reason: "execution_failed"` when the tool returned an error. This is still a `200`.
- `status: "failed"` with `closure_reason: "execution_interrupted"` when the tool sent the change, but Home Assistant reported a failure or the tool couldn't confirm it landed. Check the result before you retry. This is still a `200`.
- `result` is `{ tool_result, outcome }`. It adds `refused_before_write: true` when the tool refused before writing anything, or cancelled media that never started playing.
- An approval that already ended comes back unchanged.

Phoenix waits up to 30 seconds for a Home Assistant action, or up to 15 seconds for a notification. An action still running after that usually keeps going, and the text in `tool_result` has `partial: true`. If it fails later, only Home Assistant's log shows that.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 409 | `conflict` | `adminError.approvalWipeInProgress` | Phoenix data is being deleted. |
| 404 | `not_found` | `adminError.approvalNotFound` | No approval has this ID. |
| 409 | `conflict` | `adminError.approvalProcessing` | Another approve call is running it now. |
| 409 | `conflict` | `adminError.approvalExecutionInterrupted` | An earlier approve call reached the action and never reported back. Check the result before doing anything else. |
| 400 | `invalid_request` | `adminError.approvalSecretValueMissing` | The request asks for a value and the body has no `secret_value`, or an empty one. It stays pending. |
| 400 | `invalid_request` | `adminError.approvalSecretValueTooLong` | `secret_value` is longer than 4,096 characters. It stays pending. |
| 400 | `invalid_request` | `adminError.approvalSecretValueControl` | `secret_value` holds a line break or another control character. It stays pending. |
| 400 | `invalid_request` | `adminError.approvalTakesNoSecretValue` | The body has a `secret_value` and the request asks for none. It stays pending. |
| 409 | `conflict` | `adminError.approvalExpired` | It was past `expires_at`, so this call closed it as `expired`. Nothing ran. |
| 404 | `not_found` | `adminError.approvalAccessKeyInactive` | The access key is no longer active. Phoenix closes the approval as `cancelled`, reason `access_key_inactive`. |
| 409 | `conflict` | `adminError.approvalHealthEnding` | Your Health access ends too soon for this fix to finish. Phoenix closes the approval as `cancelled`, reason `health_grant_ending`. Nothing ran. |
| 404 | `not_found` | `adminError.approvalCredentialEnded` | The key was rotated after the request arrived, or the OAuth sign-in that asked has ended. Phoenix closes the approval as `cancelled`, reason `access_key_rotated` or `oauth_sign_in_ended`. |
| 403 | `forbidden` | `adminError.approvalCapabilityDenied` | The capability is now set to {{label:caps.modeDeny}} for this key. Phoenix closes the approval as `failed`, reason `capability_denied`. |
| 503 | `service_unavailable` | `adminError.killSwitchEngaged` | The kill switch is on. Phoenix closes the approval as `cancelled`, reason `kill_switch`. |
| 409 | `conflict` | `adminError.healthDisabled` | The request is a Health fix and the {{label:settings.healthLabel}} is disabled. Phoenix closes the approval as `cancelled`, reason `health_disabled`. Nothing ran. |
| 503 | `service_unavailable` | `adminError.approvalRecordFailed` | Phoenix couldn't save `execution_started_at`, or couldn't close an approval that can no longer run. Nothing ran and the approval is still pending. |
| 400 | `invalid_request` | `adminError.approvalExecutorMissing` | Phoenix has no way to run this tool. Nothing ran. |
| 500 | `internal_error` | `adminError.approvalExecutionUncertain` | The run raised an error. Phoenix closes the approval as `failed`, reason `execution_interrupted`, and you can't approve it again. |
| 500 | `internal_error` | `adminError.approvalOutcomeNotSaved` | The action finished, but Phoenix couldn't save its result with the approval. You can't approve it again. Its `approval/executed` or `approval/failed` entry in the audit log says what happened. |

In that audit log entry, `finalization` says why Phoenix couldn't save the result:

- `not_saved`: the save failed. Phoenix later closes the approval as `failed`, reason `execution_interrupted`.
- `missing_after_execution`: the approval disappeared while the action ran.
- `conflict`: the approval ended with another status while the action ran.

These six errors close the approval for good, even if the cause looks temporary: `approvalAccessKeyInactive`, `approvalHealthEnding`, `approvalCredentialEnded`, `approvalCapabilityDenied`, `killSwitchEngaged`, and `healthDisabled`. Fixing the cause afterward doesn't reopen the approval.

### Approve several {#batch-approve}

Approves a list of requests in order, one at a time, with the same steps as [Approve](guide:#approve). Unless `continue_on_failure` is `true`, the batch stops at the first approval that doesn't come back as `200` with `status: "approved"`. If the client disconnects, the running approval finishes and the rest stay pending.

| Field | Type | Notes |
|---|---|---|
| `approval_ids` | array of strings | Required. 1 to 50 IDs, each a non-empty string, with no repeats. |
| `continue_on_failure` | boolean | Optional, default `false`. With `true`, Phoenix tries every approval and the response adds `failures`. A Health plan uses it, since its fixes are independent. |

A valid request always answers `200`:

```json
{
  "applied": [{ "approval_id": "...", "tool_name": "..." }],
  "failed": {
    "approval_id": "...",
    "tool_name": "...",
    "status": 409,
    "error": "conflict",
    "message": "...",
    "message_key": "adminError.approvalProcessing"
  },
  "remaining": ["..."]
}
```

- `applied` lists the approvals that ran successfully. An approval that was already approved counts as applied.
- `failed` is `null` when every approval applied. Otherwise, it describes the first approval that didn't apply.
- In `failed`, `status` is the HTTP status and `error` is the error code. Without a code, `error` is the `closure_reason`, or else `"failed"`.
- `failed` carries `message_key` and `message_params` when the item's error had them.
- `remaining` lists the IDs the batch didn't try. If `continue_on_failure` is `true`, it's empty.
- `failures` appears only when `continue_on_failure` is `true`. It lists every approval that didn't apply, in the same shape as `failed`, which is also its first item.

Each approval the batch tries adds its usual audit log entries, and the batch adds one `approval/batch_approve` entry with the counts.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.approvalIdsNonEmpty` | `approval_ids` is missing, empty, or holds something other than non-empty strings. |
| 400 | `invalid_request` | `adminError.approvalIdsUnique` | An ID repeats. |
| 400 | `invalid_request` | `adminError.approvalBatchMaximum` | More than 50 IDs. `message_params.max` is 50. |
| 400 | `invalid_request` | `adminError.approvalBatchContinueBoolean` | `continue_on_failure` isn't a boolean. |

### Reject {#reject}

Rejects a pending approval, so the action never runs.

| Field | Type | Notes |
|---|---|---|
| `reason` | string | Optional. Stored in `closure_reason`. |

The response is the updated record with `status: "rejected"`. An approval that already ended comes back unchanged with `200`. A pending approval past `expires_at` closes as `expired` instead.

Rejecting a recovery review also records that you checked it. If the recovery record refuses that, you get `409` `conflict` with one of the keys in [Act on a record](guide:#recovery-action).

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.approvalReasonString` | `reason` isn't a string. |
| 404 | `not_found` | `adminError.approvalNotFound` | No approval has this ID. |
| 409 | `conflict` | `adminError.approvalProcessing` | An approve call is running it now. |
| 409 | `conflict` | `adminError.approvalExecutionInterrupted` | An earlier approve call reached the action and never reported back. Check the result first. |
| 503 | `service_unavailable` | `adminError.approvalDecisionNotSaved` | Phoenix couldn't save the decision, so the approval is still pending. Try again. |

### Cancel {#cancel}

Cancels a pending approval. It ends with `status: "cancelled"` and `closure_reason: "admin_cancelled"`. Send no body.

The response matches [Reject](guide:#reject), and so does what happens to ended and overdue approvals. The errors are the same except `approvalReasonString`. Cancelling a recovery review doesn't record that you checked it.

### Claims and events {#claims}

Phoenix fires three events on Home Assistant's event bus, so a script can follow approvals without polling:

- `phoenix_mcp_approval_requested` fires when a request starts waiting. [Events for automations](guide:topic.running#events) lists its data.
- `phoenix_mcp_approval_claimed` fires with `claimed: true` before an approved action runs. If a failure before the run leaves the approval pending, it fires again with `claimed: false`. Data: `approval_id`, `claimed`, `timestamp`.
- `phoenix_mcp_approval_resolved` fires whenever an approval reaches a final status. Data: `approval_id`, `access_key_id`, `access_key_name`, `tool_name`, `status`, `closure_reason`, `approved_by_user_id`, `timestamp`.

A page that loads while a run is under way sees `in_progress: true` in [List approvals](guide:#list-approvals) and [Read one approval](guide:#read-approval).

Related: [Events for automations](guide:topic.running#events)

## Configuration history {#history}

```
GET    /api/phoenix-mcp/admin/versions
GET    /api/phoenix-mcp/admin/versions/{version_id}
POST   /api/phoenix-mcp/admin/versions/{version_id}/restore
```

Use these to read the changes agents and restores made, and to put one side of a change back.

Phoenix records versions of these resource types:

```text
automation  script  scene      helper     dashboard  entity  device
blueprint   energy  config_entry  area    floor      label   category
statistic
```

[Phoenix MCP Pro](guide:topic.pro) also records `file`, `yaml_config`, and `esphome_yaml`.

Each version has an action: `create`, `edit`, `delete`, or `rollback`.

Phoenix keeps the newest 20 versions of each resource. Raw text over 100,000 bytes is stored as `{ "content": null, "truncated": true, "bytes": <size> }`, and you can't restore it.

Related: [Changes](guide:window.changes), [What Changes Records](guide:topic.configurationHistory)

### List versions {#list-versions}

Lists recent changes across every resource, or every version of one resource.

| Field | Type | Notes |
|---|---|---|
| `resource_type` | query, string | With `resource_id`, lists every stored version of that resource, newest first, without paging. |
| `resource_id` | query, string | Send with `resource_type`, or leave both out for the recent feed. |
| `limit` | query, integer | Recent feed only. Default 50, at most 500. A larger value counts as 500. |
| `offset` | query, integer | Recent feed only. Default 0. |

The response is `{ resource_type, resource_id, versions, total }`. Each item in `versions` is a summary:

| Field | Notes |
|---|---|
| `id` | The version ID. |
| `resource_type`, `resource_id`, `alias` | What changed, and its name. |
| `action` | `create`, `edit`, `delete`, or `rollback`. |
| `access_key_id`, `access_key_name` | The access key that made the change. |
| `approved_by_user_id` | The administrator who approved it, or who ran a restore. |
| `timestamp` | When it changed. |
| `summary`, `summary_key`, `summary_params` | A short description, and its translation key and values. |
| `has_before`, `has_after` | Whether the version holds a before or after side. |

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.versionResourcePairRequired` | Only one of `resource_type` and `resource_id` was sent. |

The paging errors in [Request bodies](guide:topic.adminApi#bodies) also apply.

### Read one version {#read-version}

Returns one version in full: the summary fields without `has_before` and `has_after`, plus `before`, `after`, and `request_id`.

It adds `restore_refusals: { before, after }`. Each side is `null`, or a reason Phoenix would refuse to restore that side: `yaml_tags`, `audit_only`, `template_incompatible`, or `entity_missing`.

A dashboard version also has `restore_active_content: { before, after }`. Each side lists the templates, custom cards, and external URLs that restoring it would add or change in the current layout. A restore doesn't wait for approval, so check them first.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.versionNotFound` | No version has this ID. |

### Restore a version {#restore-version}

Applies one side of a version to the live configuration. An empty body is fine.

| Field | Type | Notes |
|---|---|---|
| `side` | string | Optional. `"before"` or `"after"`. Default `"after"`, or `"before"` when the version has no after side. |
| `expected_latest_id` | string or null | Optional. When set, the restore applies nothing unless this is the ID of the resource's newest version. |

Send `expected_latest_id` to make sure no other change landed since you last read the history. If one did, you get `stale_version`. Read the history again and decide.

The restore runs with your authority as administrator. Phoenix records it as a `rollback` version, with you in `approved_by_user_id`. The audit log entry keeps the access key that made the original change, as `originating_access_key_id`.

The response is `200` with `{ "restored": true, version_id, resource_type, resource_id }`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.versionNotFound` | No version has this ID. |
| 400 | `invalid_request` | `adminError.restoreSideInvalid` | `side` is something other than `"before"` or `"after"`. |
| 400 | `invalid_request` | `adminError.stringOrNull` | `expected_latest_id` isn't a string or null. `message_params.field` is `expected_latest_id`. |
| 409 | `stale_version` | `adminError.restoreStale` | `expected_latest_id` is no longer the ID of the newest version. Nothing was applied. |
| 500 | `internal_error` | `adminError.restoreFailed` | The restore raised an error. |
| 409 | `restore_unverified` | `adminError.restoreUnverified` | Phoenix sent the restore, but reading the resource back doesn't match. It might be partly applied, so check before you retry. |
| 400 | `invalid_request` | `adminError.restoreNoConfigSide` | That side holds no configuration to restore. |
| 400 | `invalid_request` | `adminError.restoreYamlTags` | The version holds YAML tags such as `!secret` or `!include`. Re-create it by hand. |
| 400 | `invalid_request` | a recovery key | Configuration recovery refuses the restore, for example because Phoenix can't take a complete safety copy. The keys are listed in [Act on a record](guide:#recovery-action). |
| 400 | `invalid_request` | `adminError.restoreToolReported` | The restore tool refused for another reason. `message_params.detail` holds its own English text. |
| 400 | `invalid_request` | `adminError.restoreNotApplicable` | The restore couldn't be applied to the current configuration. |

## {{label:attention.title}} {#attention}

```
GET    /api/phoenix-mcp/admin/attention
POST   /api/phoenix-mcp/admin/attention/{kind}/{record_id}
```

Use these to find agent and calendar actions whose outcome Phoenix doesn't know, and to mark them checked once you have looked.

Related: [{{label:attention.title}}](guide:window.attention)

### List items {#attention-items}

The response is `{ items }`. Each item is one of these:

- An agent action whose outcome is unknown: `{ id, "kind": "agent", tool, access_key_name, started_at, dispatch_result }`.
- A calendar write whose outcome is unknown: `{ id, "kind": "calendar", tool, access_key_name, started_at, entity_id, "dispatch_result": "unknown" }`. Its `tool` is `<operation>_calendar_event`.
- `{ "id": "calendar_storage", "kind": "calendar_storage" }` when Phoenix can't read its calendar records.
- `{ "id": "audit_storage", "kind": "audit_storage" }` when Phoenix's last audit log save failed.
- `{ "id": "rules", "kind": "rules_unreadable" }` when Phoenix can't read the guardrails file. Until you repair it, every entity is hidden from agents.

When a request wrote to a calendar, its calendar item replaces the agent item for the same request.

### Mark an action checked {#attention-review}

Records that you checked the outcome of one agent or calendar action. Put the item's `kind` and `id` in the path. Phoenix saves only your review, without running the action again or undoing it.

| Field | Type | Notes |
|---|---|---|
| `checked_outcome` | boolean | Required. Must be exactly `true`. |

You must still be an active administrator in Home Assistant. The response is `{ "reviewed": true }`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.attentionCheckRequired` | `checked_outcome` isn't `true`. |
| 403 | `forbidden` | `adminError.adminRequired` | You're no longer an active administrator. |
| 404 | `not_found` | `adminError.attentionNotReviewable` | `kind` is something other than `agent` or `calendar`. |
| 503 | `service_unavailable` | `adminError.attentionSaveFailed` | Phoenix couldn't save the review. The action still needs review. |
| 409 | `conflict` | `adminError.attentionReviewConflict` | The action is still running, or someone already reviewed it. Reload the list. |

## Configuration recovery {#recovery}

```
GET    /api/phoenix-mcp/admin/config-recovery
POST   /api/phoenix-mcp/admin/config-recovery/{recovery_id}
```

Use these to read the safety copies Phoenix takes before configuration writes, and to check, clear, or restore them.

Related: [Safety copies](guide:topic.configurationHistory#recovery)

### List recovery records {#recovery-records}

Returns `{ records }`, newest first, without paging. Each record has these fields:

| Field | Notes |
|---|---|
| `id` | The recovery ID. |
| `resource`, `operation` | What the write changed, and how. |
| `access_key_id` | The access key that made the write. |
| `created_at` | When Phoenix took the copy. |
| `phase` | `prepared`, `dispatching`, `partial`, `unknown`, `verified`, `not_applied`, or `reviewed`. |
| `before`, `source`, `expected` | The stored copies, and what the write was meant to produce. |
| `observations` | What Phoenix saw after the phase changed. |
| `reviewed_by` | Who reviewed it, once someone has. |
| `active` | `true` while the write is still running. |

Phoenix always keeps active records and records in `prepared`, `dispatching`, `partial`, or `unknown`. It keeps the rest for 30 days, at most 20 per resource and 256 in all.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 503 | `service_unavailable` | `adminError.recoveryStorageUnavailable` | Phoenix couldn't load its recovery records. |

### Act on a record {#recovery-action}

Inspects, reviews, deletes, or restores one record, chosen by `action`.

| Field | Type | Notes |
|---|---|---|
| `action` | string | Required. `inspect`, `reviewed`, `delete`, or `restore`. |
| `side` | string | For `restore` only. `"before"` or `"source"`. |

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 404 | `not_found` | `adminError.recoveryNotFound` | No record has this ID. |
| 400 | `invalid_request` | `adminError.recoveryUnknownAction` | `action` isn't one of the four. |
| 400 | `invalid_request` | `adminError.recoverySideRequired` | `side` is missing, or that side has no stored copy. |
| 400 | `invalid_request` | `adminError.recoveryManualOnly` | Phoenix can't restore this kind of copy. Restore it by hand. |
| 409 | `conflict` | a recovery key | The record refuses the action. The key names why. |

The recovery keys are `adminError.recoveryStorageUnavailable`, `adminError.recoveryOperationActive`, `adminError.recoveryCommandRunning`, `adminError.recoveryResolveInApprovals`, `adminError.recoveryFull`, `adminError.recoveryReviewBeforeRemoving`, `adminError.recoveryReviewBeforeRestoring`, `adminError.recoveryChangedAfterReview`, `adminError.recoveryAuthorityChanged`, `adminError.recoveryHelperUnreadable`, `adminError.recoverySnapshotUnsafe`, and `adminError.recoverySnapshotUnsafeAt`. Any other refusal uses `adminError.recoveryBlocked`. `adminError.recoverySnapshotUnsafeAt` names the refused place in `message_params.location`.

### Inspect {#recovery-inspect}

Reads the current state of what the record covers. It never proves which request caused that state. The response depends on the kind of copy:

- A restart receipt: `{ runtime_replaced, "execution_attribution": "unproven" }`.
- A storage helper: `{ observed, helper_present, "execution_attribution": "unproven" }`.
- A Template helper: `{ observed, entry_present, "execution_attribution": "unproven" }`.
- Anything else: `{ "status": "manual_verification_required" }`.

### Review and delete {#recovery-review}

`reviewed` marks the record reviewed and answers `{ "status": "reviewed" }`. `delete` removes it and answers `{ "status": "delete" }`. Delete needs the phase `verified`, `not_applied`, or `reviewed`.

Both refuse while the write is still running, or while a Home Assistant command Phoenix sent hasn't finished.

### Restore {#recovery-restore}

Writes the chosen side back. The record must be inactive, in phase `verified`, `not_applied`, or `reviewed`, with a stored copy on that side.

- Phoenix restores storage helpers, Template helpers, Energy preferences, blueprint sources, and dashboard registry, layout, and resource copies.
- The Marketplace edition always refuses copies of configuration file text, because it doesn't write file text back. [Phoenix MCP Pro](guide:topic.pro) can restore them.
- Every other kind, including restart receipts and Zigbee copies, answers `400` with `adminError.recoveryManualOnly`.

A restore answers `200` with `{ result, outcome }`, where `result` is the restore tool's result. If the restore tool itself refuses or fails, the status is still `200`, with `result.isError: true` and the tool's own text. Check `result` as well as the status code.

## Dashboard card catalog {#card-catalog}

```
GET    /api/phoenix-mcp/admin/card_catalog
POST   /api/phoenix-mcp/admin/card_catalog
```

The card catalog lists the custom dashboard cards a browser found. The panel sends the reports, so you rarely need to.

### Read the catalog {#read-catalog}

The response is `{ harvested, entries, harvested_at, resource_count, failed_imports, resource_fingerprint }`. `harvested` stays `false` until a browser reports. That isn't the same as having no custom cards.

Each item in `entries` has `type`, `name`, `description`, `documentation_url`, `preview`, `available`, `has_visual_editor`, `stub_config`, and `source`. `source` is `picker` or `element`.

### Report a harvest {#report-catalog}

Replaces the whole catalog with what a browser found.

| Field | Type | Notes |
|---|---|---|
| `entries` | array | Required. Phoenix keeps at most 500 entries, one per `type`. It cuts a `type` to 120 characters and drops a `stub_config` over 2,000 bytes. |
| `resource_count` | number | Optional. How many dashboard resources the browser saw. |
| `failed_imports` | array of `{ url, error }` | Optional. Phoenix keeps at most 50. |

Phoenix cleans every field and skips bad entries instead of failing. It reads the dashboard resources itself and stores `resource_fingerprint`, a SHA-256 over their types and URLs. The fingerprint is `null` when Phoenix can't read them.

The response is `{ harvested, harvested_at, cards, available, failed_imports }`. The last three are counts.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.entriesListRequired` | `entries` is missing or isn't an array. |
