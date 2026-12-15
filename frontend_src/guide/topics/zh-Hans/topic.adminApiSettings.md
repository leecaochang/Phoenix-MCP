---
{ "id": "topic.adminApiSettings", "title": "设置与系统端点", "parent": "topic.adminApi", "order": 50, "keywords": ["设置", "配置", "系统", "清除", "重置", "信息", "版本", "目录", "翻译"], "sectionKeywords": { "settings": ["PATCH", "设置对象"], "settings-read": ["计算字段", "tool_routing_qualified_languages", "esphome_builder"], "settings-change": ["验证", "校验", "副作用"], "writable-settings": ["默认", "范围", "钳制", "kill_switch", "rule_buttons_enabled"], "api-only": ["shadow", "工具审核", "observe", "advise", "local_shadow", "hybrid", "command_routing_languages", "command_routing_timeout_ms", "decision_shadow_enabled"], "wipe": ["删除全部", "恢复出厂设置", "WIPE", "wipe_core", "wipe_providers", "wipe_rules"], "confirmations": ["确认", "确认字段"], "info": ["版本", "工具数量", "home_companion_reach"], "catalog": ["语言", "区域设置", "字符串", "翻译"], "audit": ["请求日志", "审计日志", "筛选"], "conversations": ["对话日志", "转录", "历史"], "voice-pipeline": ["Assist 管道", "语音助手", "首选助手"], "ai-task": ["AI 任务", "数据生成", "图像生成", "默认实体", "image_preferred"], "routing": ["命令路由", "识别", "预览", "统计", "请求预算", "决策提供商"] } }
---
使用这些端点读取和更改 Phoenix 的全局设置、清除其数据，以及读取其日志、版本和路由计数。每个端点都遵循[管理 API](guide:topic.adminApi)概述中的规则。

相关：[错误](guide:topic.adminApi#errors)、[AI 提供商账户端点](guide:topic.adminApiProviders)、[{{label:agentchat.title}} 端点](guide:topic.adminApiChat)

## 设置 {#settings}

```
GET    /api/phoenix-mcp/admin/settings
PATCH  /api/phoenix-mcp/admin/settings
```

读取和更改{{label:shell.tabSettings}}工作区背后的设置。要了解各项设置的作用，请参见[{{label:workspace.general}}](guide:window.settingsGeneral)、[{{label:workspace.safety}}](guide:window.settingsSafety)、[{{label:workspace.logs}}](guide:window.settingsLogs)、[{{label:settings.agentcliCard}}](guide:window.settingsChat)、[{{label:workspace.homeAssistant}}](guide:window.settingsHome)、[{{label:settings.healthLabel}}](guide:window.settingsHealth) 和 [{{label:workspace.aiProviders}}](guide:window.settingsProviders)。

### 读取设置 {#settings-read}

`GET /api/phoenix-mcp/admin/settings` 返回每项[可写设置](guide:#writable-settings)以及这些只读字段：

- `tool_routing_qualified_languages`
- `assist_api_supported`
- `voice_agent_pipeline_supported`
- `voice_agent_pipeline_preferred`
- `voice_agent_pipeline_id`，仅由[{{label:settings.voiceCard}}助手](guide:#voice-pipeline)端点设置
- `ai_task_supported`
- `esphome_integration`、`esphome_builder` 和 `esphome_builder_live`

### 更改设置 {#settings-change}

`PATCH /api/phoenix-mcp/admin/settings` 接受可写设置的任意子集。没有设置需要确认字段，`kill_switch` 也不例外。

Phoenix 在写入任何内容之前检查每个值。第一个问题会拒绝整个请求，不会发生任何更改。

接受的更改会产生这些效果：

- Phoenix 会取消正在进行的决策工作，并丢弃尚未使用的路由结果。仍在等待审批的路由命令在您批准时会失败。
- 启用 `access_key_presets_enabled` 会给每个没有预设的密钥一个名为“Default preset”的预设。
- 开启 `kill_switch` 会丢弃开放中的 OAuth 登录时段和等待批准的登录。已批准的登录会保留并暂停。
- 开启 `kill_switch` 还会取消正在运行的健康扫描，并结束所有健康访问。
- 关闭 `kill_switch` 会重新打开智能体路由。
- `kill_switch` 开启时，{{label:settings.voiceCard}}只回复自己不可用，{{label:settings.assistCard}}不提供任何工具。{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和{{label:settings.aiDecisionsHeading}}实体不可用。
- 更改 `voice_agent_`、`ai_task_` 或 `ai_image_` 设置会立即应用到该功能。更改 `decision_provider_id` 还会应用到{{label:settings.aiDecisionsHeading}}。
- `rule_buttons_enabled` 和 `agentcli_global` 会在页面下次完整加载时生效。

审计日志会记录更改，包含每个已更改设置的旧值和新值。响应与读取相同。如果{{label:settings.voiceCard}}不再完全设置好，但 Home Assistant 保留了 Phoenix 的助手，响应会添加 `voice_agent_pipeline_kept: true`。它是唯一助手或删除失败时，Home Assistant 会保留它。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.unknownFields` | 某个字段不可写，例如 `voice_agent_pipeline_id`。`message_params` 包含 `fields`。 |
| 400 | `invalid_request` | `adminError.booleanRequired` | 某个布尔设置收到了其他类型。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.valueAllowed` | `audit_flush_interval`、`audit_log_maxlen`，或某个风格、详细级别或路由模式设置的值不被允许。`message_params` 包含 `field` 和 `values`。 |
| 400 | `invalid_request` | `adminError.integerRequired` | `audit_flush_interval`、`audit_log_maxlen`、`agentcli_memory_chars`、`agentcli_max_iterations` 或 `provider_catalog_refresh_hours` 无法读作整数。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.routingLanguagesInvalid` | `command_routing_languages` 不是列表、重复了某种语言，或指定了已安装的语音助手语言、`zh-Hans` 和 `zh-Hant` 以外的语言。 |
| 400 | `invalid_request` | `adminError.conversationLimitInvalid` | {{label:conversations.title}}限制、`command_routing_timeout_ms`、`decision_timeout_ms` 或 `decision_request_budget` 不是 JSON 整数或超出范围。`message_params` 包含 `field`、`min` 和 `max`。 |
| 400 | `invalid_request` | `adminError.accessKeyIdOrNull` | `assist_bound_access_key_id` 不是字符串或 `null`。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.activeAccessKeyRequired` | 某个访问密钥设置指定的不是活动密钥。 |
| 400 | `invalid_request` | `adminError.stringOrNull` | 其他访问密钥设置，或某个提供商、决策账户或模型设置，不是字符串或 `null`。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.configuredProviderRequired` | 某个提供商设置指定的账户不存在。`message_params` 包含 `field`。 |
| 400 | `invalid_request` | `adminError.imageProviderRequired` | `ai_image_provider_id` 指定的账户类型不是 `chatgpt`、`gemini`、`grok`、`meta`、`minimax`、`opencode`、`openrouter` 或 `qwen`，或其端点没有图像 API。 |
| 400 | `invalid_request` | `adminError.decisionProviderRequired` | 在没有决策账户的情况下启用了某个决策功能。 |
| 400 | `invalid_request` | `adminError.toolRoutingUnqualified` | 为没有合格语言的模型把工具审核模式设为 `advise`。 |

### 可写设置 {#writable-settings}

“拒绝”表示超出范围的值返回 `400`。“钳制”表示 Phoenix 将其移到最近的边界。“决策账户”是决策类型的账户，“对话账户”是其他任何账户。对于接受 `null` 的设置，空字符串同样会将其设为 `null`。

| 设置 | 类型和范围 | 默认值 | 说明 |
|---|---|---|---|
| `kill_switch` | boolean | `false` | 关闭它会打开智能体路由。开启时，聊天路由返回 `503`。参见[紧急停止开关](guide:window.settingsSafety#kill-switch)。 |
| `disable_all_logging` | boolean | `false` | 面板以相反方式显示它，即 **{{label:settings.logEnableLabel}}**。参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-enable)。 |
| `log_allowed` | boolean | `true` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-allowed)。 |
| `log_denied` | boolean | `true` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-denied)。 |
| `log_rate_limited` | boolean | `true` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-rate-limited)。 |
| `log_entity_names` | boolean | `true` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-entity-ids)。 |
| `log_client_ip` | boolean | `true` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-client-ip)。 |
| `notify_on_rate_limit` | boolean | `false` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#notify-rate-limit)。 |
| `notify_on_approval` | boolean | `true` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#notify-approval)。 |
| `audit_flush_interval` | integer：0、5、10、15、30 或 60 分钟 | 15 | 否则拒绝。接受数字字符串。参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-flush)。 |
| `audit_log_maxlen` | integer：100、1000、5000 或 10000 | 10000 | 否则拒绝。接受数字字符串。参见[{{label:workspace.logs}}](guide:window.settingsLogs#log-max-entries)。 |
| `conversation_log_enabled` | boolean | `false` | 参见[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-log)。 |
| `conversation_log_max_entries` | integer，1 到 2000 | 100 | 拒绝。需要 JSON 整数。参见[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-entries)。 |
| `conversation_log_max_days` | integer，1 到 365 | 7 | 拒绝。需要 JSON 整数。参见[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-days)。 |
| `conversation_log_max_mb` | integer，1 到 250（十进制 MB） | 25 | 拒绝。需要 JSON 整数。参见[{{label:workspace.logs}}](guide:window.settingsLogs#conversation-size)。 |
| `debug_capture_all` | boolean | `false` | 仅限 [Phoenix MCP Pro](guide:topic.pro)。参见[{{label:workspace.logs}}](guide:window.settingsLogs#debug-capture-all)。 |
| `rule_buttons_enabled` | boolean | `false` | 在页面下次完整加载时生效。参见[{{label:workspace.general}}](guide:window.settingsGeneral#inject)。 |
| `hide_empty_my_workspace` | boolean | `false` | 参见[{{label:workspace.general}}](guide:window.settingsGeneral#hide-empty-my)。 |
| `access_key_presets_enabled` | boolean | `false` | 启用会给每个没有预设的密钥一个名为“Default preset”的预设。参见[{{label:workspace.general}}](guide:window.settingsGeneral#presets)。 |
| `agentcli_global` | boolean | `true` | 在页面下次完整加载时生效。参见[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-global)。 |
| `health_enabled` | boolean | `true` | 禁用它会结束每位管理员的健康访问，并停止正在运行的扫描。参见[健康检查端点](guide:topic.adminApiHealth)。 |
| `agentcli_memory_chars` | integer，0 到 960000 | 200000 | 钳制。接受数字字符串。参见[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-memory)。 |
| `agentcli_max_iterations` | integer，3 到 100 | 20 | 钳制。接受数字字符串。参见[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-steps)。 |
| `agentcli_conversation_style` | `direct`、`warm`、`calm_guide`、`lively`、`technical`、`explanatory`、`sarcastic`、`caveman`、`pirate`、`butler`、`shakespearean`、`drama_queen`、`grumpy_teenager`、`nature_documentary`、`starship_computer` 或 `noir_detective` | `direct` | 参见[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style)。 |
| `agentcli_detail_level` | `concise`、`balanced` 或 `detailed` | `concise` | 参见[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-detail)。 |
| `agentcli_home_focused` | boolean | `false` | 偏好，不是安全控制。参见[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-home-focused)。 |
| `agentcli_routing_mode` | `off`、`auto`、`local` 或 `hybrid` | `off` | 面板只写入 `off` 和 `auto`。`hybrid` 需要决策账户。参见[{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-commands)和[仅 API 设置](guide:#api-only)。 |
| `agentcli_routing_shadow_enabled` | boolean | `false` | 仅 API。参见[仅 API 设置](guide:#api-only)。 |
| `voice_agent_routing_mode` | `off`、`auto`、`local_shadow`、`local` 或 `hybrid` | `off` | 面板只写入 `off` 和 `auto`。参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-commands)和[仅 API 设置](guide:#api-only)。 |
| `command_routing_languages` | 路由语言标签列表，无重复 | `["en"]` | 仅 API。空列表会暂停使用它的模式中的识别。参见[仅 API 设置](guide:#api-only)。 |
| `command_routing_timeout_ms` | integer，50 到 5000 | 500 | 仅 API。拒绝。需要 JSON 整数。 |
| `decision_provider_id` | 决策账户 ID 或 `null` | `null` | 正在使用的决策账户。设置它也会设置默认值。`null` 会禁用影子观察、所有工具审核、{{label:settings.aiDecisionsHeading}}和每个 `hybrid` 模式。参见[{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider)。 |
| `decision_provider_default_id` | 决策账户 ID 或 `null` | `null` | 选定的默认值，在决策提供商禁用时保留。在正在使用账户时设置它会切换到该账户。 |
| `decision_shadow_enabled` | boolean | `false` | 仅 API。启用它需要决策账户。参见[仅 API 设置](guide:#api-only)。 |
| `decision_timeout_ms` | integer，250 到 30000 | 5000 | 拒绝。需要 JSON 整数。参见[{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-timeout)。 |
| `decision_request_budget` | integer，每小时 0 到 100000 | 0 | 0 表示不限。拒绝。需要 JSON 整数。参见[{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-request-limit)。 |
| `agentcli_tool_routing_mode` | `off`、`observe` 或 `advise` | `off` | 仅 API。参见[仅 API 设置](guide:#api-only)。 |
| `voice_agent_tool_routing_mode` | `off`、`observe` 或 `advise` | `off` | 仅 API。参见[仅 API 设置](guide:#api-only)。 |
| `ai_task_tool_routing_mode` | `off`、`observe` 或 `advise` | `off` | 仅 API。参见[仅 API 设置](guide:#api-only)。 |
| `provider_catalog_refresh_enabled` | boolean | `true` | 参见[{{label:workspace.aiProviders}}](guide:window.settingsProviders#provider-checks)。 |
| `provider_catalog_refresh_hours` | integer，6 到 720 | 24 | 钳制。接受数字字符串。参见[{{label:workspace.aiProviders}}](guide:window.settingsProviders#provider-checks-hours)。 |
| `assist_bound_access_key_id` | 活动访问密钥 ID 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#assist-access-key)。 |
| `voice_agent_enabled` | boolean | `false` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-enable)。 |
| `voice_agent_access_key_id` | 活动访问密钥 ID 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-access-key)。 |
| `voice_agent_provider_id` | 对话账户 ID 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-provider)。 |
| `voice_agent_model` | string 或 `null` | `null` | Phoenix 不会对照提供商检查它。参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-model)。 |
| `voice_agent_conversation_style` | 同 `agentcli_conversation_style` | `direct` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-style)。 |
| `voice_agent_detail_level` | 同 `agentcli_detail_level` | `concise` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-detail)。 |
| `voice_agent_home_focused` | boolean | `false` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#voice-home-focused)。 |
| `ai_task_enabled` | boolean | `false` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-enable)。 |
| `ai_task_access_key_id` | 活动访问密钥 ID 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-access-key)。 |
| `ai_task_decisions_enabled` | boolean | `false` | 需要正在使用决策账户。参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-decisions-enable)。 |
| `ai_task_decisions_access_key_id` | 活动访问密钥 ID 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-decisions-access-key)。 |
| `ai_task_provider_id` | 对话账户 ID 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-provider)。 |
| `ai_task_model` | string 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-model)。 |
| `ai_task_conversation_style` | 同 `agentcli_conversation_style` | `direct` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-style)。 |
| `ai_task_detail_level` | 同 `agentcli_detail_level` | `balanced` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-task-detail)。 |
| `ai_image_enabled` | boolean | `false` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-enable)。 |
| `ai_image_access_key_id` | 活动访问密钥 ID 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-access-key)。 |
| `ai_image_provider_id` | `chatgpt`、`gemini`、`grok`、`meta`、`minimax`、`opencode`、`openrouter` 或 `qwen` 账户 ID，或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-provider)。 |
| `ai_image_model` | string 或 `null` | `null` | 参见[{{label:workspace.homeAssistant}}](guide:window.settingsHome#ai-image-model)。 |

## 没有面板控件的设置 {#api-only}

面板没有这些设置和值的控件。只能通过 API 设置它们。

- `agentcli_routing_mode` 的 `local` 和 `hybrid`：面板都显示为启用。`hybrid` 需要决策账户。
- `voice_agent_routing_mode` 的 `local_shadow`、`local` 和 `hybrid`。使用决策账户时，面板设置的 `auto` 值按 `hybrid` 工作；否则按 `local` 工作。
- `agentcli_routing_shadow_enabled`：在聊天路由关闭时，运行 {{label:agentchat.title}} 命令识别但不据此执行操作。任何把任一路由模式设为 `off` 或 `auto` 的 `PATCH` 都会禁用它。
- `command_routing_languages`：用于 `local_shadow`、`local`、`hybrid` 和后台观察的语言，来自已安装的语音助手句子语言加上 `zh-Hans` 和 `zh-Hant`。`auto` 则使用每个已安装的语音助手语言。
- `command_routing_timeout_ms`：本地识别可以花费的时间，以毫秒为单位。
- `decision_shadow_enabled`：把识别遗漏的{{label:settings.voiceCard}}命令发送给决策提供商，仅作为观察，在 `voice_agent_routing_mode` 为 `local` 或 `local_shadow` 时生效。任一路由模式设为 `off` 或 `auto` 会禁用它。

三种工具审核模式要求决策提供商在模型提议的每次工具调用运行前检查它。它们是 `agentcli_tool_routing_mode`、`voice_agent_tool_routing_mode` 和 `ai_task_tool_routing_mode`。

- `observe` 和 `advise` 需要决策账户。
- `advise` 还需要合格语言。`tool_routing_qualified_languages` 列出它们。为空时，Phoenix 会以 `adminError.toolRoutingUnqualified` 拒绝 `advise`。
- {{label:personas.home_companion.label}} 密钥跳过工具审核。

相关：[命令如何路由](guide:topic.commandRouting)

## 移除时保留设置 {#keep-settings}

```
GET /api/phoenix-mcp/admin/keep_settings
POST /api/phoenix-mcp/admin/keep_settings
DELETE /api/phoenix-mcp/admin/keep_settings
```

如果在一天内移除 Phoenix，`POST` 会让下一次移除保留访问密钥、OAuth 登录和设置。`DELETE` 取消该选择，`GET` 返回它。

```json
{"confirm": "KEEP", "providers": true}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `confirm` | string | 必填。必须正好是 `"KEEP"`。 |
| `providers` | boolean | 必填。`true` 会保留 AI 和决策提供商账户及其 API 密钥。 |

三者都会返回当前的选择：

```json
{"active": true, "providers": true, "expires_at": "2026-12-16T09:30:00+00:00"}
```

没有选择时，`active` 为 `false`，另外两个字段为 `null`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.keepConfirmationRequired` | `confirm` 不是正好 `"KEEP"`。 |
| 400 | `invalid_request` | `adminError.keepProvidersInvalid` | `providers` 缺失或不是布尔值。 |
| 500 | `internal_error` | `adminError.keepNotSaved` | Phoenix 无法保存该选择，因此移除时仍会删除所有内容。 |

相关：[更换 Phoenix 发行版](guide:topic.pro#change-editions)

## 清除数据 {#wipe}

```
DELETE /api/phoenix-mcp/admin/wipe
```

按范围删除 Phoenix 的数据。此操作无法撤销。

```json
{"confirm": "WIPE", "wipe_core": true, "wipe_providers": true, "wipe_rules": false}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `confirm` | string | 必填。必须完全为 `"WIPE"`。 |
| `wipe_core` | boolean | 默认 `true`。 |
| `wipe_providers` | boolean | 默认 `true`。 |
| `wipe_rules` | boolean | 默认 `false`。 |

缺少标志，或标志不是布尔值，会使用其默认值。因此仅 `{"confirm": "WIPE"}` 就会清除核心数据和提供商账户。

`wipe_core` 会清除：

- 访问密钥、已归档密钥、实体提示，以及每项设置（都会恢复为默认值）。
- 所有 OAuth 登录，以及开放中的登录时段和等待批准的登录。
- 所有审批，无论待处理还是已结束。Phoenix 会消除待处理审批的通知，并报告它们已解决。
- 审计日志、{{label:conversations.title}}、版本历史，以及{{label:attention.title}}列出的结果未知的智能体写入。
- 路由统计、决策请求计数、卡片目录缓存和路由澄清。
- 速率限制计数、请求计数和通知标记。
- 每个密钥的传感器和过期计时器。智能体限时更改的集成日志级别也会恢复为原先的级别。
- {{label:settings.healthLabel}}数据：报告、设置、排除项、已忽略的发现、判断、健康访问和{{label:health.placesTitle}}。正在运行的扫描会停止。
- Phoenix 的语音助手管道，除非它是 Home Assistant 唯一的管道。
- [保留设置](guide:#keep-settings)的选择。

之后，Phoenix 会应用重置后的默认值，例如应用到{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}，以及它添加到 Home Assistant 页面的内容。如果智能体路由已关闭，Phoenix 会打开它们。

`wipe_providers` 会清除每个对话账户和决策账户及其 API 密钥。它还会清除使用它们的设置，即{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}的提供商与模型，以及正在使用的决策账户及其默认值。{{label:settings.aiDecisionsHeading}}、影子观察、工具审核和每个 `hybrid` 模式也会禁用。

`wipe_rules` 会删除每条护栏。初始护栏不会恢复，因此之后不会有任何护栏适用。它还会修复 Phoenix 无法读取的护栏文件。

没有哪个标志会清除配置恢复记录、日历写入日志或仪表盘资源记录。要移除已解决的恢复记录，请使用[审核和删除](guide:topic.adminApiApprovals#recovery-review)。

响应为 `204`，没有正文。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.wipeConfirmationRequired` | `confirm` 不完全是 `"WIPE"`。 |
| 409 | `conflict` | `adminError.approvalWipeInProgress` | 有审批正在运行。请等待它完成。仅在使用 `wipe_core` 时。 |
| 409 | `conflict` | `adminError.approvalWipeExecutionUncertain` | 某个审批可能已应用但未回报。请先检查其结果。仅在使用 `wipe_core` 时。 |
| 500 | `internal_error` | `adminError.wipeIncomplete` | 部分所选数据未能删除。您选择的其他内容均已删除。Home Assistant 日志会列出剩余的内容。 |
| 503 | `service_unavailable` | `adminError.rulesSaveFailed` | Phoenix 无法保存更改。仅限 `wipe_rules`。 |

相关：[安全设置](guide:window.settingsSafety#data-management)

### 确认字段 {#confirmations}

本页有四个路由在正文中要求确认。设置 PATCH 不要求任何确认。

| 路由 | 正文 |
|---|---|
| [移除时保留设置](guide:#keep-settings) | `{"confirm": "KEEP"}` 加上 `providers` |
| [清除数据](guide:#wipe) | `{"confirm": "WIPE"}` 加上可选的范围标志 |
| [清除{{label:conversations.title}}](guide:#clear-conversations) | 完全为 `{"confirm": true}` |
| [重置路由统计](guide:#reset-statistics) | 完全为 `{"surface": "voice", "confirm": true}`，或 `"chat"`、`"ai_task"` |

## 版本和工具 {#info}

```
GET    /api/phoenix-mcp/admin/info
```

返回 Phoenix 的版本以及它向智能体提供什么。

| 字段 | 说明 |
|---|---|
| `version` | Phoenix 的版本。 |
| `min_ha_version` | Phoenix 支持的最旧 Home Assistant 版本。 |
| `edition` | `marketplace` 或 `pro`：正在运行的发行版。 |
| `github_url` | 正在运行的发行版的存储库 URL。 |
| `marketplace_url`、`pro_url` | `marketplace` 和 `pro` 发行版的存储库 URL。 |
| `tool_count` | `total`、`native` 和 `additional`，按完整工具目录计数，与启用了哪些功能无关。 |
| `home_companion_reach` | {{label:personas.home_companion.label}} 密钥的 `control_domains`、`read_domains` 和 `sensor_classes`。 |

## 面板字符串 {#catalog}

```
GET    /api/phoenix-mcp/admin/catalog/{language}
```

返回面板某种语言的字符串。与所有其他端点不同，它在 Phoenix 仍在启动时就会响应。

响应为 `{"language": "<code>", "resources": {...}}`，使用扁平的点分键。Phoenix 会选择它提供的最接近语言，然后回退到英文。未知语言会以英文返回，`"language": "en"`。未翻译或占位符不匹配的字符串会以英文返回。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.catalogNotFound` | Phoenix 既找不到请求的目录，也找不到英文目录。 |

## 审计日志 {#audit}

```
GET    /api/phoenix-mcp/admin/audit
```

分页读取审计日志，最新的在前。它包含智能体请求、审批决定和管理员更改。

| 字段 | 类型 | 说明 |
|---|---|---|
| `limit` | integer | 默认 100，最多 500。 |
| `offset` | integer | 参见[请求体](guide:topic.adminApi#bodies)。 |
| `access_key_id` | string | 精确匹配。 |
| `outcome` | string | 精确匹配：`allowed`、`denied`、`not_found`、`rate_limited`、`not_implemented`、`invalid_request`、`pending_approval`、`cancelled` 或 `unknown`。 |
| `ip` | string | 客户端地址的一部分。 |
| `method` | string | 方法的一部分，不区分大小写。 |
| `resource` | string | 资源的一部分，不区分大小写。 |
| `request_id` | string | 精确匹配。 |
| `since` | string | ISO 时间。没有时区的时间按本地时间计算。 |

响应包含 `entries` 和 `total`。每个条目有 `request_id`、`timestamp`、`access_key_id`、`access_key_name`、`method`、`resource`、`outcome`、`client_ip` 和 `pass_through`。条目还可能包含 `payload`、`preset`、`stale_tools_advisory`、`ha_user_id` 和 `originating_access_key_id`。

由早期版本的 Phoenix 写入的条目还可能包含 `mesa_advisory`，Phoenix 已不再设置它。

由 OAuth 登录发出的请求所写入的条目还有 `oauth_app`，包含该登录的 `name` 和 `host`。

由 Phoenix 的 AI 模型发出的请求所写入的条目还有 `provider` 和 `model`：提供商类型和所用的模型。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badPagination`、`adminError.paginationNonNegative` | `limit` 或 `offset` 不是大于等于 0 的整数。 |
| 400 | `invalid_request` | `adminError.sinceTimestampInvalid` | `since` 不是有效时间。 |
| 400 | `invalid_request` | `adminError.outcomeFilterUnknown` | `outcome` 不是字段表中的 `outcome` 值之一，或为空。`message_params` 包含 `value`。 |

相关：[{{label:shell.tabAudit}}](guide:window.auditLog)、[日志记录](guide:topic.logRecords)

## {{label:conversations.title}} {#conversations}

```
GET    /api/phoenix-mcp/admin/conversations
DELETE /api/phoenix-mcp/admin/conversations
GET    /api/phoenix-mcp/admin/conversations/{entry_id}
```

读取和清除已记录的对话。使用 `conversation_log_enabled` 启用记录。

相关：[{{label:conversations.title}}](guide:window.conversationLog)

### 列出对话 {#list-conversations}

`GET /api/phoenix-mcp/admin/conversations`

| 字段 | 类型 | 说明 |
|---|---|---|
| `limit` | integer | 默认 25，最多 100。 |
| `offset` | integer | 参见[请求体](guide:topic.adminApi#bodies)。 |
| `search` | string | 匹配已记录内容，不区分大小写。Phoenix 只使用前 512 个字符。 |
| `source` | string | `mcp`、`agentcli`、`assist`、`voice`、`ai_task`、`ai_image`、`home_companion` 或 `health`。Phoenix 只使用前 64 个字符。 |
| `outcome` | string | 一个状态值，例如 `completed`、`failed`、`denied`、`pending_approval`、`cancelled`、`interrupted`、`unknown` 或 `running`。`failed` 和 `denied` 也匹配结果混合的轮次。Phoenix 只使用前 64 个字符。 |
| `since` | string | ISO 时间。没有时区的时间按本地时间计算。 |
| `grouped` | string | 为分组行设为 `true`。 |
| `request_id` | string | 只返回包含此审计请求 ID 的对话。Phoenix 只使用前 128 个字符。 |

响应包含 `entries`、`total`、`enabled`、`available`、`bytes` 和 `max_bytes`。条目最新的在前。

每个条目有 `id`、`source`、`started_at`、`updated_at`、`finished_at`、`coverage`、`status` 和 `execution_status`。它还有 `response_status`、`tool_count`、`change_count`、`omissions`、`omitted_events`、`first_tool`、`excerpt`、`prompt_attachments` 和 `health_step`。

分组条目还有 `latest_at`。{{label:agentchat.title}} 对话会添加 `turns`（最早的在前）和 `history_missing`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badPagination`、`adminError.paginationNonNegative` | `limit` 或 `offset` 不是大于等于 0 的整数。 |
| 400 | `invalid_request` | `adminError.sinceTimestampInvalid` | `since` 不是有效时间。 |

### 打开对话 {#open-conversation}

`GET /api/phoenix-mcp/admin/conversations/{entry_id}` 返回完整的已存储记录，包含其事件以及任何内容被省略的原因。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.conversationNotFound` | 没有对话具有此 ID，或它已过期。 |

### 清除{{label:conversations.title}} {#clear-conversations}

`DELETE /api/phoenix-mcp/admin/conversations` 只接受 `{"confirm": true}`，并返回 `{"cleared": true}`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.conversationClearConfirm` | 正文不完全是 `{"confirm": true}`。 |
| 503 | `service_unavailable` | `adminError.conversationStorageUnavailable` | 日志已在内存中清除，但保存失败。请重试。 |

## {{label:settings.voiceCard}}助手 {#voice-pipeline}

```
POST   /api/phoenix-mcp/admin/voice_agent/pipeline
DELETE /api/phoenix-mcp/admin/voice_agent/pipeline
POST   /api/phoenix-mcp/admin/voice_agent/pipeline/preferred
DELETE /api/phoenix-mcp/admin/voice_agent/pipeline/preferred
```

创建和移除使用 Phoenix {{label:settings.voiceCard}}的 Home Assistant 助手，并选择它是否为首选。

相关：[Home Assistant 设置](guide:window.settingsHome#voice-assistant)

### 创建助手 {#create-pipeline}

`POST /api/phoenix-mcp/admin/voice_agent/pipeline`

| 字段 | 类型 | 说明 |
|---|---|---|
| `preferred` | boolean | 可选。默认 `true`。使助手成为 Home Assistant 的首选助手。 |

请先完整设置{{label:settings.voiceCard}}：已启用，并有访问密钥、提供商和模型。如果 Phoenix 的助手仍然存在，Phoenix 会复用它。

响应包含 `pipeline_id`、`name` 和 `preferred`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.booleanRequired` | `preferred` 不是布尔值。 |
| 404 | `not_found` | `adminError.setupMissing` | Phoenix 尚未设置。 |
| 400 | `invalid_request` | `adminError.assistPipelineUnavailable` | Home Assistant 没有助手支持。 |
| 400 | `invalid_request` | `adminError.voiceAgentNotConfigured` | {{label:settings.voiceCard}}尚未完全设置并启用。 |
| 400 | `invalid_request` | `adminError.assistPipelineFailed` | 创建助手失败。 |

### 移除助手 {#remove-pipeline}

`DELETE /api/phoenix-mcp/admin/voice_agent/pipeline` 会在需要时把首选权移到另一个助手，然后删除 Phoenix 的助手。响应包含 `ok: true` 和 `kept`。

当 Home Assistant 仍保留该助手时，`kept` 为 `true`，因为它已经是唯一助手，或删除失败。

### 首选助手 {#preferred-pipeline}

`POST` 让 Phoenix 的助手成为首选，`DELETE` 停止它作为首选但保留它。两者都不接受正文。响应包含 `pipeline_id` 和 `preferred`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.assistPipelineUnavailable` | Home Assistant 没有助手支持。 |
| 400 | `invalid_request` | `adminError.assistantSetupFirst` | 还没有 Phoenix 助手。 |
| 400 | `invalid_request` | `adminError.assistantOnlyOneStaysPreferred` | Phoenix 的是唯一助手，因此它保持首选。 |
| 400 | `invalid_request` | `adminError.assistantPreferredFailed` | 保存首选设置失败。 |

## 默认实体 {#ai-task}

```
GET    /api/phoenix-mcp/admin/ai_task/preferred
POST   /api/phoenix-mcp/admin/ai_task/preferred
DELETE /api/phoenix-mcp/admin/ai_task/preferred
GET    /api/phoenix-mcp/admin/ai_task/evaluate_preferred
POST   /api/phoenix-mcp/admin/ai_task/evaluate_preferred
DELETE /api/phoenix-mcp/admin/ai_task/evaluate_preferred
GET    /api/phoenix-mcp/admin/ai_task/image_preferred
POST   /api/phoenix-mcp/admin/ai_task/image_preferred
DELETE /api/phoenix-mcp/admin/ai_task/image_preferred
```

读取和设置 Home Assistant 的默认数据生成实体。`POST` 让 Phoenix 的 {{label:settings.aiTaskCard}}实体成为默认，替换其他任何实体。`DELETE` 仅在默认实体是 Phoenix 的时候清除它。

`preferred` 端点返回以下字段：

| 字段 | 说明 |
|---|---|
| `supported` | Home Assistant 的 AI 任务集成是否可用。 |
| `entity_id` | Phoenix 的 {{label:settings.aiTaskCard}}实体，或在 {{label:settings.aiTaskCard}}完全设置好之前为 `null`。 |
| `gen_data_entity_id` | 当前默认实体。 |
| `gen_data_name` | 当前默认实体的名称。 |
| `is_preferred` | Phoenix 的实体是否为默认。 |

`evaluate_preferred` 端点对 Home Assistant 的默认{{label:settings.aiDecisionsHeading}}实体执行相同操作。它们返回 `entity_id`、`evaluate_entity_id`、`evaluate_name` 和 `is_preferred`。

`image_preferred` 端点对 Home Assistant 的默认图像生成实体执行相同操作。它们返回 `entity_id`、`gen_image_entity_id`、`gen_image_name` 和 `is_preferred`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 404 | `not_found` | `adminError.setupMissing` | Phoenix 尚未设置。 |
| 400 | `invalid_request` | `adminError.aiTaskNotConfigured` | 仅限对 `preferred` 的 `POST`。Phoenix 的 {{label:settings.aiTaskCard}}尚未完全设置并启用。 |
| 400 | `invalid_request` | `adminError.aiDecisionsNotConfigured` | 仅限对 `evaluate_preferred` 的 `POST`。Phoenix 的{{label:settings.aiDecisionsHeading}}实体尚未用访问密钥启用。 |
| 400 | `invalid_request` | `adminError.aiImageNotConfigured` | 仅限对 `image_preferred` 的 `POST`。Phoenix 的 {{label:settings.aiImageCard}}尚未完全设置并启用。 |
| 400 | `invalid_request` | `adminError.aiTaskPreferencesUnavailable` | 仅限 `POST`。Home Assistant 没有保存默认值的位置。 |
| 400 | `invalid_request` | `adminError.aiTaskPreferredFailed` | 仅限对 `preferred` 的 `POST`。保存默认值失败。 |

相关：[{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task-default)、[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image-default)

## 命令路由 {#routing}

```
GET    /api/phoenix-mcp/admin/command-routing/preview
POST   /api/phoenix-mcp/admin/command-routing/preview
GET    /api/phoenix-mcp/admin/command-routing/statistics
DELETE /api/phoenix-mcp/admin/command-routing/statistics
```

测试 Phoenix 会如何路由一个句子，并读取路由计数和总量。

相关：[命令如何路由](guide:topic.commandRouting)、[阅读路由统计](guide:topic.routingStatistics)

### 实时计数器 {#routing-counters}

`GET /api/phoenix-mcp/admin/command-routing/preview` 返回实时计数器。除 `request_budget` 外，它们在 Phoenix 重启时重新从零开始。

| 字段 | 说明 |
|---|---|
| `observations`、`candidates`、`reasons`、`mean_elapsed_ms`、`agent_chat` | 语音识别计数器。 |
| `decision_shadow` | 决策计数器：`observations`、`reasons`、`choices`、`busy`、`requests`、`tool_routing`、`mean_elapsed_ms`、`hybrid`、`chat_hybrid` 和 `agent_chat`。 |
| `request_budget` | `limit`、`used`、`remaining`（不限时为 `null`）、`reset_at` 和 `available`。`reset_at` 为 Unix 秒，位于下一个 UTC 小时的开始。 |

### 测试句子 {#routing-preview}

`POST /api/phoenix-mcp/admin/command-routing/preview` 显示 Phoenix 会如何路由一个句子，而不运行它。它不计入观察。

| 字段 | 类型 | 说明 |
|---|---|---|
| `access_key_id` | string | 必填。一个活动访问密钥。 |
| `sentence` | string | 必填。不能为空，最多 512 个字符。 |
| `language` | string | 默认 `en`。任何已安装的语音助手语言，包括地区和中文文字变体。 |
| `decision` | boolean | 还会询问决策提供商。 |
| `targets` | boolean | 需要 `decision`。 |
| `batch` | boolean | 需要 `decision` 和 `targets`，且不能有 `messages`。 |
| `numeric` | boolean | 需要 `batch`。 |
| `messages` | list | 更早的轮次，用于历史审核。需要 `decision`，且不能有 `targets`。 |
| `references` | boolean | 需要 `messages`。 |

Phoenix 会拒绝任何其他字段。使用 `decision` 时，测试可能向决策提供商发送请求，每个请求都计入 `decision_request_budget`。

响应包含 `route`（`local_candidate` 或 `provider`）、`reason`、`proposal`、`executed: false`、`elapsed_ms`、`voice_observations` 和 `decision_observations`。根据选项，它还可能包含 `decision_shadow`、`batch_review` 或 `context_review`。

如果测试期间密钥或设置发生变化，结果为 `route: provider`，`reason: authority_changed`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.routingPreviewInvalid` | 某个字段缺失、过长、类型错误、不允许，或组合不允许。 |
| 400 | `invalid_request` | `adminError.activeAccessKeyRequired` | `access_key_id` 指定的不是活动密钥。 |

### 路由统计 {#routing-statistics}

`GET /api/phoenix-mcp/admin/command-routing/statistics` 返回已保存的总量，跨重启保留。响应包含 `voice`、`chat` 和 `ai_task`（“评估”动作），各含：

- `since`
- `outcomes`：`local`、`decision`、`provider`、`pending`、`failed`、`cancelled` 和 `refused`
- `provider_turns`
- `decision_usage` 和 `provider_usage`，各含 `requests`、`reports`、`input_tokens` 和 `output_tokens`

对于 `ai_task`，`decision` 表示回答，`refused` 表示拒绝。

### 重置统计 {#reset-statistics}

`DELETE /api/phoenix-mcp/admin/command-routing/statistics` 重置一个界面的总量：

```json
{"surface": "voice", "confirm": true}
```

把 `surface` 设为 `voice`、`chat` 或 `ai_task`。响应会显示重置后的所有界面。决策请求计数不会被重置。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.routingStatisticsResetInvalid` | 正文不完全是有效的 `surface` 加上 `confirm: true`。 |
