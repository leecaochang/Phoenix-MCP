---
{"id": "topic.adminApiChat", "title": "Agent Chat Endpoints", "parent": "topic.adminApi", "order": 40, "keywords": ["chat", "agent turn", "SSE", "stream"], "sectionKeywords": {"chat": ["agentcli/chat", "turn", "access_key_id"], "chat-options": ["thinking", "effort", "temperature", "max_tokens", "show_thinking"], "chat-images": ["attachments", "image", "JPEG", "PNG", "GIF", "base64"], "events": ["keepalive", "text/event-stream", "Server-Sent Events", "ready", "status", "thinking_delta", "assistant_delta", "focus_declined", "tool_call", "tool_progress", "approval_required", "approval_resolved", "tool_image", "tool_result", "usage", "notice", "continue_required", "error", "messages", "done", "event stream", "SSE"]}, "covers": ["custom_components/phoenix_mcp/agent_chat_views.py", "custom_components/phoenix_mcp/agent_chat.py", "custom_components/phoenix_mcp/agent_turn.py"]}
---
Run {{label:agentchat.title}} turns from your own code. Every endpoint follows the rules in the [Admin API](guide:topic.adminApi) overview.

Related: [{{label:agentchat.title}}](guide:window.agentChat), [AI Provider Account Endpoints](guide:topic.adminApiProviders), [Errors](guide:topic.adminApi#errors)

## Running a chat turn {#chat}

```
POST   /api/phoenix-mcp/agentcli/chat
```

This endpoint runs one Agent Chat turn and streams it back as Server-Sent Events. The path sits outside `/admin`, but still needs an administrator.

While the kill switch is on, this route answers `503`. If the kill switch was on when Phoenix started, Home Assistant answers `404` until you turn it off.

Related: [Kill switch](guide:topic.killSwitch)

### Request body {#chat-body}

```json
{
  "access_key_id": "...",
  "instance_id": "...",
  "user": "turn off the kitchen lights",
  "messages": [{"role": "user", "content": "..."}],
  "options": {"effort": "high"},
  "language": "en"
}
```

| Field | Type | Notes |
|---|---|---|
| `access_key_id` | string | Required. The access key the agent works under. It must be active. |
| `health_mode` | boolean | `true` runs the turn under your own Health access. `access_key_id` must then be its ID. |
| `instance_id` | string | Required. The [provider account](guide:topic.adminApiProviders#providers) to use. |
| `model` | string | Optional. Overrides the account's model for this turn. |
| `user` | string | The new message. Required unless you send `attachments` or `continue: true`. |
| `attachments` | list | Images for this message. See [Images](guide:#chat-images). |
| `messages` | list | The earlier turns, which you store and send back. |
| `options` | object | Model options. See [Options](guide:#chat-options). |
| `continue` | boolean | `true` resumes a turn paused at the round limit, without adding a message. |
| `turn_started_at` | string | With `continue: true`, send the `turn_started_at` from `continue_required`, so the model sees the same date and time as before the pause. If it isn't a past ISO 8601 time with a time zone, Phoenix ignores it. |
| `language` | string | The language for command routing. The panel always sends it. |
| `log_conversation_id` | string | Groups turns into one thread in the {{label:conversations.title}}. |

Phoenix doesn't keep the `messages` list, so store the one from the `messages` event and send it back in `messages` with the next turn. Each provider stores tool calls in its own format, so start with an empty list when you change `instance_id`, as {{label:agentchat.title}} does.

Keep the `"phoenix_routed": true` flag on a reply Phoenix wrote for a routed command, so the AI model receives that reply as quoted data.

The round limit is the `agentcli_max_iterations` setting. Reply style, detail level, and {{label:settings.homeFocused}} mode come from the {{label:settings.agentcliCard}} settings when the request starts. A turn under your Health access always uses a fixed style and detail level.

Related: [{{label:settings.agentcliCard}}](guide:window.settingsChat), [How a command is routed](guide:topic.commandRouting)

### Options {#chat-options}

Phoenix uses each option only where the provider supports it.

| Field | Type | Notes |
|---|---|---|
| `thinking` | boolean | Enables the model's reasoning. Default `true` for Claude and MiniMax. Other kinds use the provider's own default. If a Claude model declares an off setting, `false` sends it and limits `effort` to `high`. MiniMax-M4, MiniMax-M4-Highspeed, and MiniMax-M3.1-Flash always think. For them, `false` only removes `effort` from the request. For DeepSeek-Flash on MiniMax, `false` turns thinking off. |
| `effort` | string | `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, or `max`, depending on the model. Claude takes `low` to `max` and defaults to `high`. For Claude, Phoenix sends no effort for any other value, including an empty string. Other kinds use the provider's own default. On MiniMax, only MiniMax-M4, MiniMax-M4-Highspeed, MiniMax-M3.1-Flash, and DeepSeek-Flash accept `low` to `max`. |
| `show_thinking` | boolean | Whether to show the model's reasoning. |
| `temperature` | number | The provider's sampling temperature. |
| `max_tokens` | integer | The most tokens the model can write. Claude and MiniMax only. Default 32,000 for Claude and 131,072 for MiniMax. |

### Images {#chat-images}

Each attachment is `{"mime_type": "image/jpeg", "data": "<base64>"}`.

- Send at most four images, each JPEG, PNG, or GIF.
- Each image is at most 2 MiB decoded and 8,000 pixels on a side. All attached images together are at most 4 MiB.
- The image's own header must match its `mime_type`.
- Images already in `messages` have their own 4 MiB limit. If they go over it, Phoenix answers `413`.

This route accepts a body of up to 6,706,518 bytes. Everything except the images must still fit in 1 MiB.

### Errors before the stream {#chat-errors}

Phoenix runs these checks in order and answers with the HTTP status of the first one that fails. The [body errors](guide:topic.adminApi#bodies) apply too. While Phoenix is still starting, it answers `setupIncomplete` before it reads the body.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 413 | `request_too_large` | `adminError.bodyTooLarge` | The body is over its limit, or the images already in `messages` are over theirs. |
| 404 | `not_found` | `adminError.setupMissing` | Phoenix isn't set up. |
| 503 | `service_unavailable` | `adminError.serviceStopping` | Home Assistant is shutting down. |
| 503 | `service_unavailable` | `adminError.setupIncomplete` | Phoenix is still starting. |
| 503 | `service_unavailable` | `adminError.serviceDisabled` | The kill switch is on. |
| 404 | `not_found` | `adminError.accessKeyNotFound` | No access key has this ID, it's another administrator's Health access, or `health_mode` is `true` and the ID isn't a Health access. |
| 409 | `conflict` | `adminError.healthDisabled` | The key is your Health access and the {{label:settings.healthLabel}} is disabled. |
| 400 | `invalid_request` | `adminError.accessKeyInactive` | The access key isn't active. |
| 404 | `not_found` | `adminError.providerNotConfigured` | No provider account has this ID. |
| 400 | `invalid_request` | `adminError.providerModelMissing` | No model is selected for the account. |
| 400 | `invalid_request` | `adminError.attachmentsInvalid`, `adminError.attachmentsTooMany`, `adminError.attachmentTooLarge`, `adminError.attachmentUnsupported`, `adminError.attachmentDimensions`, `adminError.attachmentsTooLarge` | An image can't be read, or breaks one of the [image limits](guide:#chat-images). |
| 400 | `invalid_request` | `adminError.attachmentsContinue` | Images were sent with `continue: true`. They go only with a new message. |
| 400 | `invalid_request` | `adminError.attachmentsCompanion` | Images were sent with a {{label:personas.home_companion.label}} key, which takes text only. |
| 400 | `invalid_request` | `adminError.attachmentsVisionUnsupported` | The model doesn't accept images. |
| 400 | `invalid_request` | `adminError.nothingToContinue` | `continue: true` was sent, but there's no conversation to continue. |
| 400 | `invalid_request` | `adminError.emptyMessage` | The message is empty, with no images. |
| 400 | `invalid_request` | `adminError.invalidHostHeader` | The request's `Host` header doesn't form a URL. |

## Event stream {#events}

When a turn starts, Phoenix answers `200` with `text/event-stream` and the `X-Phoenix-Request-ID` header. Each frame is an event name and a JSON object:

```
event: assistant_delta
data: {"text": "Turning off the kitchen lights."}
```

Phoenix sends a `: keepalive` comment every 15 seconds. Once the stream starts, problems arrive as `error` events, never as an HTTP status. Fields marked optional appear only when they have a value.

| Event | Data fields | Notes |
|---|---|---|
| `ready` | `provider` (the kind), `model`, `access_key_id` | Always the first event. |
| `status` | `provider` (the label), `step`, `tools`, `phase`, `seconds`; during a retry also `attempt`, `detail`, `detail_code` | `phase` is `waiting`, `thinking`, or `retrying`. Sent when a model call starts and on each change. Until reply text or a tool call arrives, it's also sent every 30 seconds. |
| `thinking_delta` | `text` | Reasoning text, only when the provider streams it. |
| `assistant_delta` | `text` | Reply text. |
| `focus_declined` | none | The model declined a request outside the home in {{label:settings.homeFocused}} mode. Phoenix removes the model's marker from the reply. |
| `tool_call` | `id`, `name`, `arguments` | Sent before the tool runs. |
| `tool_progress` | `id`, `message`; optional `message_key`, `message_params` | Live status of a long tool, at most every 2 seconds. |
| `approval_required` | `approval_id`, `tool_name`, `review_url`, `expires_at`, `diff`; optional `plan_id`, `follows` | For a tool call the model makes, the turn waits up to 900 seconds for a decision. After a routed command or a {{label:personas.home_companion.label}} request, the turn ends instead. A Health plan fix comes with `plan_id`, and the turn goes on without waiting. If you ask for a modification, the model reads your message, and the turn's next `approval_required` event includes `follows`. That field holds the `approval_id` of the request you asked to modify. |
| `approval_resolved` | `approval_id`, `status`, `reason`; optional `reason_kind` | `reason_kind` is `execution` when the approved action failed. |
| `tool_image` | `id`, `name`, `index`, `mime_type`, `data` | A base64 image from a tool result. |
| `tool_result` | `id`, `name`, `is_error`, `summary` | `summary` is shortened for display. |
| `usage` | `input_tokens`, `output_tokens`, `context_tokens`, `cache_read_tokens`, `cache_write_tokens` | The provider's totals for the turn so far, only when it reports usage. |
| `notice` | `code`, `message` | `code` is `bad_tool_call_retry`, `max_tokens_stop`, or `empty_turn`. |
| `continue_required` | `iterations`, `turn_started_at` | The turn paused at the round limit. Send the next request with `continue: true` and this `turn_started_at`. |
| `error` | `code`, `message`; optional `retryable`, `outcome`, `diagnostic`, `message_params`, `provider_detail`, `provider_code`, `rate_limit`, `refused` | `code` includes `cancelled`, `internal`, `kill_switch`, `unauthorized`, `provider_account_changed`, `too_many_tool_calls`, `review_changed`, `outcome_unknown`, `output_limit`, `invalid_request`, and the provider's own codes. |
| `messages` | `messages` | The full updated transcript. Keep it for the next turn. |
| `done` | `stop_reason` | The last event, unless the turn ends with an `internal` error. `stop_reason` is `error` after a failed or cancelled turn. |

When every tool call in one model response only reads, Phoenix might run them at the same time. Several `tool_call` events can then arrive before their `tool_result` events. Match each result to its call by `id`.

Related: [Approval and Change Endpoints](guide:topic.adminApiApprovals), [{{label:agentchat.title}}](guide:window.agentChat#approvals)
