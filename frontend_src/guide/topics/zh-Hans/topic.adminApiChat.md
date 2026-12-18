---
{ "id": "topic.adminApiChat", "title": "{{label:agentchat.title}} 端点", "parent": "topic.adminApi", "order": 40, "keywords": ["聊天", "智能体轮次", "SSE", "流"], "sectionKeywords": { "chat": ["agentcli/chat", "轮次", "access_key_id"], "chat-options": ["思考", "努力", "温度", "max_tokens", "show_thinking"], "chat-images": ["附件", "图像", "JPEG", "PNG", "GIF", "base64"], "events": ["保活", "text/event-stream", "Server-Sent Events", "ready", "status", "thinking_delta", "assistant_delta", "focus_declined", "tool_call", "tool_progress", "approval_required", "approval_resolved", "tool_image", "tool_result", "usage", "notice", "continue_required", "error", "messages", "done", "事件流", "SSE"] } }
---
从您自己的代码运行 {{label:agentchat.title}} 轮次。每个端点都遵循[管理 API](guide:topic.adminApi)概述中的规则。

相关：[{{label:agentchat.title}}](guide:window.agentChat)、[AI 提供商账户端点](guide:topic.adminApiProviders)、[错误](guide:topic.adminApi#errors)

## 运行聊天轮次 {#chat}

```
POST   /api/phoenix-mcp/agentcli/chat
```

运行一个 {{label:agentchat.title}} 轮次，并以 Server-Sent Events 流式返回。注意路径：它位于 `/admin` 之外，但仍需要管理员。

紧急停止开关开启时，此路由返回 `503`。如果 Phoenix 启动时紧急停止开关已开启，Home Assistant 会在您关闭它之前返回 `404`。

相关：[紧急停止开关](guide:topic.killSwitch)

### 请求体 {#chat-body}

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

| 字段 | 类型 | 说明 |
|---|---|---|
| `access_key_id` | string | 必填。智能体工作所用的访问密钥。它必须处于活动状态。 |
| `health_mode` | boolean | `true` 表示在您自己的健康访问下运行此轮次。此时 `access_key_id` 必须是它的 ID。 |
| `instance_id` | string | 必填。要使用的[提供商账户](guide:topic.adminApiProviders#providers)。 |
| `model` | string | 可选。覆盖此轮次中账户的模型。 |
| `user` | string | 新消息。除非发送 `attachments` 或 `continue: true`，否则必填。 |
| `attachments` | list | 此消息的图像。参见[图像](guide:#chat-images)。 |
| `messages` | list | 之前的轮次，由您保存并发回。 |
| `options` | object | 模型选项。参见[选项](guide:#chat-options)。 |
| `continue` | boolean | `true` 会继续在轮次限制处暂停的轮次，不添加新消息。 |
| `turn_started_at` | string | 与 `continue: true` 一起发送 `continue_required` 中的 `turn_started_at`，让模型看到与暂停前相同的日期和时间。如果它不是带时区的过去 ISO 8601 时间，则会被忽略。 |
| `language` | string | 命令路由使用的语言。面板始终发送它。 |
| `log_conversation_id` | string | 在{{label:conversations.title}}中把轮次归入同一个对话。 |

Phoenix 不保留 `messages` 列表，因此请保存 `messages` 事件中的列表，并在下一轮次中通过 `messages` 发回。每个提供商以自己的格式保存工具调用，因此更改 `instance_id` 时请像 {{label:agentchat.title}} 一样从空列表开始。

对于 Phoenix 为路由命令写的回复，请保留其 `"phoenix_routed": true` 标记，这样 AI 模型会把该回复作为引用的数据接收。

轮次限制是 `agentcli_max_iterations` 设置。回复风格、{{label:settings.detailLevel}}和“{{label:settings.homeFocused}}”模式在请求开始时取自 {{label:settings.agentcliCard}} 设置。在您的健康访问下运行的轮次始终使用固定的风格和详细程度。

相关：[{{label:settings.agentcliCard}}](guide:window.settingsChat)、[命令如何路由](guide:topic.commandRouting)

### 选项 {#chat-options}

Phoenix 只在提供商支持的地方使用每个选项。

| 字段 | 类型 | 说明 |
|---|---|---|
| `thinking` | boolean | 启用模型的推理。Claude 和 MiniMax 默认为 `true`。其他类型使用提供商自己的默认值。如果 Claude 模型声明了关闭设置，`false` 会发送该设置，并把 `effort` 限制为最高 `high`。MiniMax-M4、MiniMax-M4-Highspeed 和 MiniMax-M3.1-Flash 始终思考。对它们来说，`false` 只会从请求中去掉 `effort`。对于 MiniMax 上的 DeepSeek-Flash，`false` 会关闭思考。 |
| `effort` | string | `none`、`minimal`、`low`、`medium`、`high`、`xhigh` 或 `max`，视模型而定。Claude 接受 `low` 到 `max`，默认为 `high`；对于 Claude，任何其他值（包括空字符串）都不发送 effort。其他类型使用提供商自己的默认值。在 MiniMax 上，只有 MiniMax-M4、MiniMax-M4-Highspeed、MiniMax-M3.1-Flash 和 DeepSeek-Flash 接受 `low` 到 `max`。 |
| `show_thinking` | boolean | 是否显示模型的推理。 |
| `temperature` | number | 提供商的采样温度。 |
| `max_tokens` | integer | 模型最多可以写入的 Token 数。仅限 Claude 和 MiniMax。Claude 默认 32000，MiniMax 默认 131072。 |

### 图像 {#chat-images}

每个附件为 `{"mime_type": "image/jpeg", "data": "<base64>"}`。

- 最多发送 4 张图像，每张为 JPEG、PNG 或 GIF。
- 每张图像解码后最多 2 MiB，每边最多 8000 像素，所有附加图像合计最多 4 MiB。
- 图像自身的头部必须与其 `mime_type` 匹配。
- `messages` 中已有的图像有单独的 4 MiB 限制。超出会返回 `413`。

此路由接受最大 6,706,518 字节的正文。除图像外的所有内容仍不得超过 1 MiB。

### 流开始前的错误 {#chat-errors}

Phoenix 依次运行这些检查，并以第一个未通过的检查的 HTTP 状态回应。[正文错误](guide:topic.adminApi#bodies)也适用。Phoenix 仍在启动时，会在读取正文之前回应 `setupIncomplete`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 413 | `request_too_large` | `adminError.bodyTooLarge` | 正文超出其限制，或 `messages` 中已有的图像超出其限制。 |
| 404 | `not_found` | `adminError.setupMissing` | Phoenix 尚未设置。 |
| 503 | `service_unavailable` | `adminError.serviceStopping` | Home Assistant 正在关闭。 |
| 503 | `service_unavailable` | `adminError.setupIncomplete` | Phoenix 仍在启动。 |
| 503 | `service_unavailable` | `adminError.serviceDisabled` | 紧急停止开关已开启。 |
| 404 | `not_found` | `adminError.accessKeyNotFound` | 没有访问密钥具有此 ID、它是另一位管理员的健康访问，或 `health_mode` 为 `true` 而此 ID 不是健康访问。 |
| 409 | `conflict` | `adminError.healthDisabled` | 该密钥是您的健康访问，且{{label:settings.healthLabel}}已禁用。 |
| 400 | `invalid_request` | `adminError.accessKeyInactive` | 访问密钥不活动。 |
| 404 | `not_found` | `adminError.providerNotConfigured` | 没有提供商账户具有此 ID。 |
| 400 | `invalid_request` | `adminError.providerModelMissing` | 账户没有选择模型。 |
| 400 | `invalid_request` | `adminError.attachmentsInvalid`、`adminError.attachmentsTooMany`、`adminError.attachmentTooLarge`、`adminError.attachmentUnsupported`、`adminError.attachmentDimensions`、`adminError.attachmentsTooLarge` | 图像无法读取，或违反某条[图像限制](guide:#chat-images)。 |
| 400 | `invalid_request` | `adminError.attachmentsContinue` | 图像与 `continue: true` 一起发送。图像只能随新消息发送。 |
| 400 | `invalid_request` | `adminError.attachmentsCompanion` | 图像与 {{label:personas.home_companion.label}} 密钥一起发送，而它只接受文本。 |
| 400 | `invalid_request` | `adminError.attachmentsVisionUnsupported` | 模型不接受图像。 |
| 400 | `invalid_request` | `adminError.nothingToContinue` | 发送了 `continue: true`，但没有可继续的对话。 |
| 400 | `invalid_request` | `adminError.emptyMessage` | 消息为空，且没有图像。 |
| 400 | `invalid_request` | `adminError.invalidHostHeader` | 请求的 `Host` 标头无法构成 URL。 |

## 事件流 {#events}

开始的轮次返回 `200`，`Content-Type` 为 `text/event-stream`，并带有 `X-Phoenix-Request-ID` 头。每帧是一个事件名和一个 JSON 对象：

```
event: assistant_delta
data: {"text": "Turning off the kitchen lights."}
```

Phoenix 每 15 秒发送一条 `: keepalive` 注释。流开始后，问题会以 `error` 事件到达，绝不以 HTTP 状态到达。标记为可选的字段仅在它们有值时出现。

| 事件 | 数据字段 | 说明 |
|---|---|---|
| `ready` | `provider`（类型）、`model`、`access_key_id` | 始终是第一个事件。 |
| `status` | `provider`（标签）、`step`、`tools`、`phase`、`seconds`；重试期间还有 `attempt`、`detail`、`detail_code` | `phase` 为 `waiting`、`thinking` 或 `retrying`。在模型调用开始时、每次变化时，以及在回复文本或工具调用到达之前每 30 秒发送一次。 |
| `thinking_delta` | `text` | 推理文本，仅在提供商流式发送时。 |
| `assistant_delta` | `text` | 回复文本。 |
| `focus_declined` | 无 | 在“{{label:settings.homeFocused}}”模式下，模型拒绝了关于家之外的请求。Phoenix 会从回复中移除模型的标记。 |
| `tool_call` | `id`、`name`、`arguments` | 在工具运行前发送。 |
| `tool_progress` | `id`、`message`；可选 `message_key`、`message_params` | 长时间运行工具的实时状态，最多每 2 秒一次。 |
| `approval_required` | `approval_id`、`tool_name`、`review_url`、`expires_at`、`diff`；可选 `plan_id`、`follows` | 对于模型发起的工具调用，轮次最多等待 900 秒以获取决定。在路由命令或 {{label:personas.home_companion.label}} 请求之后，轮次会直接结束。健康检查计划中的修复带有 `plan_id`，轮次不等待，继续进行。如果您要求修改，智能体读到该要求后，该轮次的第一个 `approval_required` 事件会带有 `follows`，即您要求修改的请求的 `approval_id`。 |
| `approval_resolved` | `approval_id`、`status`、`reason`；可选 `reason_kind` | 当已批准的操作失败时，`reason_kind` 为 `execution`。 |
| `tool_image` | `id`、`name`、`index`、`mime_type`、`data` | 来自工具结果的 base64 图像。 |
| `tool_result` | `id`、`name`、`is_error`、`summary` | `summary` 会缩短以供显示。 |
| `usage` | `input_tokens`、`output_tokens`、`context_tokens`、`cache_read_tokens`、`cache_write_tokens` | 提供商到此轮次为止的总量，仅在报告用量时。 |
| `notice` | `code`、`message` | `code` 为 `bad_tool_call_retry`、`max_tokens_stop` 或 `empty_turn`。 |
| `continue_required` | `iterations`、`turn_started_at` | 轮次在限制处暂停。使用 `continue: true` 和这个 `turn_started_at` 发送下一个请求。 |
| `error` | `code`、`message`；可选 `retryable`、`outcome`、`diagnostic`、`message_params`、`provider_detail`、`provider_code`、`rate_limit`、`refused` | `code` 包括 `cancelled`、`internal`、`kill_switch`、`unauthorized`、`provider_account_changed`、`too_many_tool_calls`、`review_changed`、`outcome_unknown`、`output_limit`、`invalid_request` 以及提供商自己的代码。 |
| `messages` | `messages` | 更新后的完整对话记录。保留它用于下一轮次。 |
| `done` | `stop_reason` | 最后一个事件，除非轮次以 `internal` 错误结束。失败或被取消的轮次后，`stop_reason` 为 `error`。 |

当一次模型响应中的所有工具调用都只是读取时，Phoenix 可能会同时运行它们。此时多个 `tool_call` 事件可能先于各自的 `tool_result` 事件到达。请按 `id` 把每个结果与其调用对应起来。

相关：[审批与变更端点](guide:topic.adminApiApprovals)、[{{label:agentchat.title}}](guide:window.agentChat#approvals)
