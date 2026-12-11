---
{ "id": "topic.adminApi", "title": "管理 API", "parent": "topic.about", "order": 60, "keywords": ["API", "REST", "开发者", "端点", "集成", "脚本", "curl"], "sectionKeywords": { "auth": ["身份验证", "长期访问令牌", "401", "403", "管理员", "Bearer"], "responses": ["信封", "X-Phoenix-Request-ID", "Cache-Control", "204"], "errors": ["错误代码", "message_key", "message_params", "message_passthrough", "状态代码"], "bodies": ["413", "请求体", "JSON", "分页", "limit", "offset"], "ids": ["节点 ID", "实体 ID", "域"], "states": ["GREY", "YELLOW", "GREEN", "RED", "权限状态"] } }
---
面板构建在 Phoenix 的管理 API 之上，您也可以使用它：从脚本、自动化工具或您自己的应用。面板也是通过同样的调用管理 Phoenix 的，因此您的代码同样可以做到。

相关：[访问密钥端点](guide:topic.adminApiKeys)、[审批与变更端点](guide:topic.adminApiApprovals)、[规则端点](guide:topic.adminApiRules)、[{{label:agentchat.title}} 端点](guide:topic.adminApiChat)、[设置与系统端点](guide:topic.adminApiSettings)、[健康检查端点](guide:topic.adminApiHealth)、[智能体端点](guide:topic.agentEndpoints)

## 登录 {#auth}

每个管理端点都需要 Home Assistant 管理员。除运行 [{{label:agentchat.title}} 轮次](guide:topic.adminApiChat#chat)的 `/api/phoenix-mcp/agentcli/chat` 外，它们都位于 `/api/phoenix-mcp/admin` 下。发送任何管理员的令牌，例如长期访问令牌，作为 `Authorization: Bearer <token>`。

- 没有有效令牌时，Home Assistant 本身会在 Phoenix 运行前返回 `401`，没有 JSON 正文。
- 已登录但不是管理员的用户会收到 `403`，错误为 `forbidden`。
- Phoenix 正在启动或重新加载时，每个端点都会返回 `503`，错误为 `service_unavailable`，但位于 `/api/phoenix-mcp/admin/catalog/{language}` 的翻译目录除外。
- Phoenix 访问密钥（`phx_...`）和 OAuth 登录令牌都无法调用这些端点。这些凭据仅供智能体使用。

紧急停止开关开启时，管理 API 仍会工作。Phoenix 只拒绝以下调用：

- {{label:agentchat.title}} 轮次
- 为密钥启用 OAuth 登录、开放登录时段，以及读取或批准应用的登录请求
- 开启或延长健康访问、开始扫描、检查或修复发现、将重启加入队列、翻译审阅，以及读取更新说明的[{{label:settings.healthLabel}}调用](guide:topic.adminApiHealth)
- 批准等待中的请求，配置恢复审核除外

Phoenix 以这种方式拒绝批准时，还会取消该请求。

相关：[管理员一侧](guide:topic.security#admin)

## 响应 {#responses}

成功的调用会返回 `200` 或 `201` 和 JSON 正文，或返回 `204` 且没有正文。Phoenix 发送的每个管理 API 响应都带有 `X-Phoenix-Request-ID`。Home Assistant 的日志会在 info 级别记录它，更改的审计条目也会记录它。带正文的响应还会添加 `Cache-Control: no-store`，但 {{label:agentchat.title}} 流除外，它发送 `no-cache`。

日志记录已启用且“{{label:settings.logAllowedLabel}}”启用时，Phoenix 会以发起更改的管理员身份，把您通过 API 所做的更改记录到审计日志中。Phoenix 不记录读取，但即使“{{label:settings.logAllowedLabel}}”禁用，它也会记录审批决定。

## 错误 {#errors}

调用失败时，Phoenix 会返回状态代码和此正文：

```json
{
  "error": "invalid_request",
  "message": "English description of the problem.",
  "message_key": "adminError.badJson",
  "message_params": {}
}
```

- `error` 是后面列出的代码之一。请在代码中检查它，而不是 `message`。
- `message_key` 指定面板对消息的翻译，`message_params` 填充它。`message_params` 仅在消息有值时出现。
- 来自 Phoenix 外部的文本，例如 AI 提供商自己的错误，会带有 `message_passthrough: true`，而不是键。

| 代码 | 通常状态 | 含义 |
|---|---|---|
| `invalid_request` | 400 | 请求格式错误，或某个值超出范围。 |
| `unauthorized` | 401 | 未登录。通常由 Home Assistant 先返回，如[登录](guide:#auth)所述。如果由 Phoenix 返回，`message_key` 为 `adminError.authRequired`。 |
| `forbidden` | 403 | 您不是管理员、预设已禁用，或访问密钥不再具有该能力。 |
| `not_found` | 404 | 项目不存在。 |
| `conflict` | 409 | 当前状态不允许此操作，例如名称已被占用，或{{label:settings.healthLabel}}已禁用。 |
| `already_exists` | 409 | 项目已存在。 |
| `stale_version` | 409 | 另一项更改先到达。请重新读取并重试。 |
| `restore_unverified` | 409 | 已发送还原，但结果不匹配。重试前请检查。 |
| `oauth_busy` | 404 | 来自同一 IP 地址的等待中登录请求已经太多。参见 [OAuth 登录](guide:topic.adminApiKeys#oauth)。 |
| `request_too_large` | 413 | 正文超过其大小限制。 |
| `internal_error` | 500 | Phoenix 内部发生错误。 |
| `service_unavailable` | 503 | Phoenix 正在启动、紧急停止开关已开启，或调用所需的某项内容不可用，例如 Phoenix 无法保存的文件。 |

## 请求体 {#bodies}

发送最大 1 MiB 的 JSON 对象。{{label:agentchat.title}} 轮次可以更大，因为[其图像](guide:topic.adminApiChat#chat-images)有自己的限制。空正文视为 `{}`。无论 Content-Type 是什么，Phoenix 都会把正文按 JSON 读取。

| 问题 | 状态 | `message_key` |
|---|---|---|
| 正文超过其大小限制 | 413 | `adminError.bodyTooLarge` |
| 正文无法读取，或 2 分钟后仍未传完 | 400 | `adminError.bodyUnreadable` |
| 不是有效 JSON | 400 | `adminError.badJson` |
| JSON 不是对象 | 400 | `adminError.bodyNotObject` |

大多数分页列表接受 `limit` 和 `offset`，两者都是大于等于 0 的整数。如果 `limit` 超过端点上限，Phoenix 会使用该上限。如果值为负数，Phoenix 会返回 `400` 和 `adminError.paginationNonNegative`；如果值不是整数，则返回 `400` 和 `adminError.badPagination`。

## 路径中的 ID {#ids}

- 域是小写字母、数字和下划线，以字母开头，例如 `light`。
- 实体 ID 是域、一个点，以及小写字母、数字和下划线，例如 `light.kitchen`。
- 设备 ID 是 Home Assistant 的设备注册表 ID。
- 这些 ID 最多 255 个字符，不能包含 `<`、`>`、`"`、`'`、`&` 或 `;`。

## 权限状态 {#states}

API 对四种权限状态的命名与面板不同：

| API | 面板 | 含义 |
|---|---|---|
| `GREY` | N | 没有自己的设置。沿用上一级。 |
| `YELLOW` | R | 只读。 |
| `GREEN` | W | 读取和控制。 |
| `RED` | D | 拒绝访问。 |

相关：[权限如何判定](guide:topic.permissionResolution)
