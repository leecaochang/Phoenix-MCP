---
{ "id": "topic.agentEndpoints", "title": "智能体端点", "parent": "topic.adminApi", "order": 60, "keywords": ["MCP 端点", "JSON-RPC", "智能体 API", "phx_", "Streamable HTTP"], "sectionKeywords": { "routes": ["405", "尾随斜杠", "紧急停止开关"], "oauth": ["OAuth", "PKCE", "well-known", "令牌端点", "刷新令牌", "phxo_", "phxr_", "Client ID Metadata Document"], "bearer": ["Authorization", "Bearer", "401", "WWW-Authenticate", "未授权"], "origin": ["Origin", "浏览器", "403", "CORS"], "mcp": ["POST", "JSON-RPC", "批处理", "-32700", "-32600", "-32601", "SSE", "text/event-stream", "协议版本", "2026-07-28", "2025-03-26"], "sessions": ["Mcp-Session-Id", "旧版", "会话限制", "initialize"], "end-session": ["DELETE", "关闭会话"], "context": ["上下文文档", "format=json", "实体"], "skill": ["SKILL.md", "技能指南", "Markdown"], "skill-mcp": ["skills/list", "skills/get", "resources/read", "skill://", "io.modelcontextprotocol/skills", "技能扩展", "摘要", "sha256"], "device": ["Home-Assistant-Device-Id", "io.home-assistant/device_id", "设备 ID", "_meta", "区域"], "rate-limit": ["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After", "429", "rate_limited", "突发"] } }
---
智能体使用 Phoenix 访问密钥（`phx_...`）或 OAuth 登录通过这些路由访问 Phoenix，绝不使用 Home Assistant 令牌。[技能指南](guide:#skill)两者都不需要。

相关：[连接外部应用](guide:topic.connecting)、[访问密钥](guide:topic.security#keys)

## 路由 {#routes}

```
POST   /api/phoenix-mcp
DELETE /api/phoenix-mcp
GET    /api/phoenix-mcp/context
GET    /api/phoenix-mcp/skill
```

智能体向 `POST /api/phoenix-mcp` 发送 MCP 请求，用 `DELETE` 关闭旧版会话，从 `/context` 读取其密钥的上下文，并从 `/skill` 获取技能指南。通过 OAuth 登录的应用还会使用[登录路由](guide:#oauth)。

- POST 和 DELETE 也支持带尾随斜杠的 `/api/phoenix-mcp/`。
- `GET /api/phoenix-mcp` 返回 `405`。
- 如果您在 Home Assistant 运行期间开启紧急停止开关，这些路由会返回 `503`。
- 如果 Home Assistant 启动时紧急停止开关已开启，在您关闭它之前，这些路由和[登录路由](guide:#oauth)都返回 `404`。

## 发送密钥 {#bearer}

在 `Authorization` 头中把密钥作为 `Bearer phx_...` 发送。密钥是 `phx_` 后跟 64 个字符。绝不要把它放在 URL 中。即使头正确，Phoenix 也会拒绝 `token` 或 `access_token` 查询参数，以及任何包含密钥或 OAuth 令牌的其他参数。

通过 OAuth 登录的应用以同样方式发送其访问令牌，即 `Bearer phxo_...`。该令牌代表登录时被批准的密钥。本节中的每项密钥检查都适用于该密钥。

除技能外的每个路由都会按此顺序检查密钥：

| 状态 | `error` | 条件 |
|---|---|---|
| 503 | `service_unavailable` | Phoenix 正在启动或关闭。 |
| 503 | `service_unavailable` | 紧急停止开关已开启。 |
| 401 | `unauthorized` | URL 带有 `token` 或 `access_token` 查询参数，或其他包含密钥或 OAuth 令牌的参数。 |
| 401 | `unauthorized` | `Authorization` 头不以 `Bearer ` 开头。 |
| 401 | `unauthorized` | 值不是完整的密钥或 OAuth 访问令牌。 |
| 401 | `unauthorized` | 没有密钥具有此值。 |
| 401 | `unauthorized` | 密钥已被吊销或已过期。已过期的密钥会移到归档。 |
| 429 | `rate_limited` | 密钥超过其速率限制。参见[速率限制](guide:#rate-limit)。 |

每个 `401` 都带有 `WWW-Authenticate: Bearer realm="Phoenix MCP"`。当任一密钥允许 OAuth 登录，且请求通过 HTTPS 到达 Home Assistant 自己的某个 URL 时，该头还会指明 `resource_metadata`。在这种情况下，对于已结束的 OAuth 令牌，它还会添加 `error="invalid_token"`。

Phoenix 会更新通过这些检查的密钥的 `last_used_at`，即使速率限制随后拒绝了该请求。

当 `phx_` 密钥未知、已吊销或已过期时，Home Assistant 日志会记录一条警告，包含客户端地址，但绝不包含密钥。第一次之后，每个地址每 10 分钟最多记录一条警告，并附上期间被拒绝的次数。

缺失或格式错误的密钥不会记录，因为应用会故意发送这样的请求来找到登录页面。

当其中某项检查未通过时，正文比管理 API 的更简单，只有 `error` 和 `message`。这些错误带有 `X-Phoenix-Request-ID`，但没有 `message_key`，也没有 `Cache-Control`。

```json
{ "error": "unauthorized", "message": "Unauthorized." }
```

相关：[错误](guide:topic.adminApi#errors)

## OAuth 登录 {#oauth}

Phoenix 为无法发送密钥的应用运行自己的 OAuth 2.1 服务器。它从不使用 Home Assistant 自己的登录，并拒绝 Home Assistant 的令牌。

```
GET    /.well-known/oauth-protected-resource/api/phoenix-mcp
GET    /.well-known/oauth-authorization-server/api/phoenix-mcp/oauth
GET    /api/phoenix-mcp/oauth/authorize
POST   /api/phoenix-mcp/oauth/token
POST   /api/phoenix-mcp/oauth/revoke
```

- 颁发者是您的 HTTPS 地址加上 `/api/phoenix-mcp/oauth`。它的文档也在两个 OpenID 发现路径上提供。
- 应用用 Client ID Metadata Document 表明身份：`client_id` 是一个 https 地址。不支持动态注册。
- 只接受 S256 PKCE。如果发送了 `resource`，它必须是您的地址加上 `/api/phoenix-mcp`。
- 授权会把浏览器转到 Phoenix 面板，由管理员为一个密钥批准此次登录。无论登录时段是否开放，它的响应都一样。授权响应带有 `iss`。
- 授权码只能使用一次，且须在 60 秒内使用。客户端、重定向地址、resource 或 PKCE 验证码不对时，授权码会被用掉。
- 在首次使用后 60 秒内再次使用授权码，会结束它产生的登录。
- 访问令牌（`phxo_`）有效期为一小时，但一小时结束时已在运行的工具调用仍会完成并返回结果。
- 每次刷新都会替换刷新令牌（`phxr_`），较早的访问令牌会在 60 秒内失效。
- 在 60 秒内，应用可以再使用被替换的刷新令牌两次，以防响应丢失或同时发起了多次刷新。
- 第四次使用、之后的任何使用，或再次使用更早的刷新令牌，都会结束此次登录。
- 吊销端点接受任一种令牌，并结束整个登录。

如果没有密钥允许 OAuth 登录，或请求不是通过 HTTPS 到达 Home Assistant 自己的某个 URL，这些路由返回 `404`。紧急停止开关不会改变这一点。除此之外，如果您在 Home Assistant 运行期间开启紧急停止开关，它们返回 `503`。

每个地址每分钟最多可向它们发出 30 个请求。IPv6 地址按其 /64 网段计数。

相关：[通过 OAuth 登录的应用](guide:topic.connecting#oauth)、[OAuth 登录端点](guide:topic.adminApiKeys#oauth)

## 浏览器来源 {#origin}

MCP 端点和上下文路由都会拒绝来自其他站点网页的请求。`Origin` 头不是 Home Assistant 自己的 URL 之一的请求会返回 `403`、`forbidden` 和消息 "Origin not allowed."。Phoenix 会在检查密钥之前检查这一点。

桌面和命令行应用不发送 `Origin`，因此不受影响。

## MCP 端点 {#mcp}

`POST /api/phoenix-mcp` 接受一条 JSON-RPC 消息或一个批处理。正文最大 1 MiB。Phoenix 支持协议修订 `2026-07-28` 和 `2025-03-26`（旧版）。

| 状态 | 正文 | 条件 |
|---|---|---|
| 200 | JSON-RPC 结果 | 请求成功。 |
| 202 | 无 | 消息是通知。 |
| 400 | JSON-RPC 错误 `-32700` | 正文为空或不是有效 JSON。 |
| 400 | JSON-RPC 错误 `-32600` | 正文不是 JSON 对象或批处理。 |
| 200 | JSON-RPC 错误 `-32601` | 旧版：方法不存在。 |
| 404 | JSON-RPC 错误 `-32601` | `2026-07-28`：方法不存在。 |
| 400 | JSON-RPC 错误 `-32600` | `2026-07-28` 下的批处理，或者为空、过大或包含 `initialize` 的旧版批处理。 |
| 400 | JSON-RPC 错误，或无 | 不含任何请求、且 Phoenix 拒绝了其中某条消息的旧版批处理。 |
| 400 | 无 | 请求没有 `id`。 |
| 400 | JSON-RPC 错误 `-32020` 或 `-32600` | 协议头或会话头重复。`2026-07-28` 返回 `-32020`，旧版返回 `-32600`。 |
| 413 | `request_too_large` | 正文超过 1 MiB。 |
| 400 | `invalid_request` | 无法读取正文，或 30 秒后正文仍未传完。 |
| 403 | `forbidden` | `Origin` 不被允许。 |
| 503 | `service_unavailable` | Phoenix 正在启动或关闭，或紧急停止开关已开启。 |

与请求不匹配的协议头会返回 JSON-RPC 错误 `-32020`。不支持的协议版本会返回 `-32022`。

要以流方式获取响应，请发送 `Accept: text/event-stream`。Phoenix 会把单个响应作为一条 SSE `message` 事件发送，并在工作时每 15 秒发送保活。

### 批处理 {#batches}

只有旧版请求可以是批处理。当批处理超过 50 项、超过密钥的突发上限，或超过其每分钟限制时，Phoenix 会以 `400` 和 `-32600` 拒绝它。

Phoenix 在运行前会按整个批处理计入速率限制。当剩余限制太少时，批处理会返回 `429`、`rate_limited` 和 `Retry-After`，且其中没有任何内容运行。

如果批处理运行期间密钥不再有效或其权限发生变化，Phoenix 会扣留结果，并以 `-32000` 答复这些请求。Phoenix 已经发送的写入可能会收到正常结果，说明操作已发送但其结果被扣留。重复操作之前，请检查 Home Assistant。

### 旧版会话 {#sessions}

在旧版修订下，`initialize` 返回 `Mcp-Session-Id` 头。在之后每个请求中发送它。

- Phoenix 总共最多保留 256 个会话，每个密钥最多 8 个。
- 会话在无使用一小时后关闭；如果从未完成初始化，则在 60 秒后关闭。
- 达到会话限制时，Phoenix 会关闭该密钥最近最少使用的空闲会话。
- 当没有空闲会话时，请求返回 `429`、JSON-RPC 错误 `-32000` 和 `Retry-After`。
- 未知的 `Mcp-Session-Id` 返回 `404` 和 `-32000`。缺失时返回 `400`。

当密钥自己的会话都忙时，`Retry-After` 为 5 秒。否则它是直到最旧会话过期的时间，至少 5 秒。

### 结束会话 {#end-session}

`DELETE /api/phoenix-mcp` 关闭旧版会话。它运行与 POST 相同的就绪、来源和密钥检查，但只应用每分钟速率限制。响应为 `204`，没有正文。

| 状态 | `error` | 条件 |
|---|---|---|
| 400 | `invalid_request` | `Mcp-Session-Id` 头缺失或重复。 |
| 404 | `not_found` | 会话不存在、已过期或属于另一个密钥。 |
| 405 | 无 | 请求使用协议修订版 `2026-07-28`，该版本没有会话。 |

### 发出请求的设备 {#device}

应用可以指明它所代表的 Home Assistant 设备，与使用 Home Assistant 自带 MCP 服务器时相同。在 `Home-Assistant-Device-Id` 头中发送设备 ID，或放在请求的 `_meta` 中的 `io.home-assistant/device_id` 下。如果两者都发送，以 `_meta` 中的值为准。`_meta` 中的 `null` 表示没有设备。

如果密钥能读取该设备，Phoenix 会以两种方式使用它的区域：

- 如果 `intent__HassTurnOn` 等内置命令使用的名称由两个实体共用，命令会作用于该区域中的那个实体。如果命令要等您批准，批准后它仍使用该区域。
- 有些命令没有指明区域，例如“打开灯”。对于这些命令，`initialize`、`server/discover` 和 `prompts/get` 的回复会告诉智能体使用该设备的区域。

如果设备未知、密钥无法读取它，或 ID 格式不正确，Phoenix 会当作没有发送设备。

## 上下文 {#context}

`GET /api/phoenix-mcp/context` 描述密钥可以访问什么。默认以纯文本返回。添加 `?format=json` 获取 JSON。它执行与 MCP 端点相同的密钥检查和速率限制，Phoenix 会在审计日志中记录每次被允许的调用，除非您的日志设置将其排除。

| 字段 | 类型 | 说明 |
|---|---|---|
| `access_key_name` | string | |
| `pass_through` | boolean | |
| `persona` | string | |
| `notes` | string 或 null | 密钥的备注。 |
| `entities` | array | 每个有 `entity_id`、`permission`（`READ` 或 `READ/WRITE`）、`area_id`，以及设置后的 `hint`。 |
| `capability_flags` | object | 适用于智能体的能力值。 |
| `rate_limit` | object | `requests_per_minute` 和 `burst_per_second`。 |

{{label:personas.home_companion.label}} 密钥只会收到 `access_key_name`、`persona`、空的 `entities`、`capability_flags` 和 `message`。

## 技能 {#skill}

`GET /api/phoenix-mcp/skill` 以 Markdown（`text/markdown`）返回完整的 Phoenix MCP 技能指南。该路由不需要密钥，也不受速率限制。此路由提供的指南不包含关于您家的任何内容，对所有人都是相同的。

Phoenix 正在启动或关闭，或紧急停止开关开启时，此路由返回 `503` 和纯文本 "Service unavailable."。其响应不带有 `X-Phoenix-Request-ID`。

### 通过 MCP 获取技能 {#skill-mcp}

MCP 端点还通过技能扩展，以名为 `phoenix` 的技能提供该指南。`server/discover` 和 `initialize` 都在其功能中声明 `io.modelcontextprotocol/skills`。支持 MCP 技能的应用会在那里找到该指南，因此您无需安装。

```
skills/list      the phoenix skill
skills/get       uri: skill://phoenix/SKILL.md
resources/read   uri: skill://phoenix/SKILL.md
```

- Phoenix 会像对待其他 MCP 请求一样，为这些方法检查密钥或 OAuth 令牌。它会在审计日志中记录每次调用，除非您的日志设置将其排除。
- Phoenix 会把每个密钥的指南裁剪到 `tools/list` 为该密钥提供的工具。例如，只读密钥不会得到编写自动化或仪表盘的建议。密钥的工具变化时，它的指南也随之变化。
- {{label:personas.home_companion.label}} 密钥是例外，得不到指南。`skills/list` 对它返回空列表，`skills/get` 和 `resources/read` 返回 `-32602`。
- 每个 `skills/list` 条目给出技能的名称和描述，以及 `SKILL.md` 的 `sha256:` 摘要和以字节为单位的大小。摘要和大小与 `resources/read` 返回给同一密钥的字节一致。
- 这三个方法都会在结果中把 `cacheScope` 设为 `private`，告诉共享缓存不要把一个密钥的指南交给另一个密钥。
- 以其他任何 `uri` 调用 `skills/get` 都返回 `-32602`。

相关：[智能体会收到什么](guide:topic.connecting#primer)

## 速率限制 {#rate-limit}

每个密钥有两个限制。`rate_limit_requests` 统计滑动 60 秒内的请求。`rate_limit_burst` 统计任意一秒内的请求。将其设为 0 可禁用突发限制。`rate_limit_requests` 为 0 会同时禁用两者。

单独的 `notifications/initialized` 和会话 `DELETE` 计入每分钟限制，但从不计入突发限制。

相关：[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

### 限制头 {#limit-headers}

成功的 MCP 响应会告诉智能体它的状况：

```http
X-RateLimit-Limit: 60
X-RateLimit-Remaining: 47
X-RateLimit-Reset: 1793612345
```

| 头 | 含义 |
|---|---|
| `X-RateLimit-Limit` | 密钥的 `rate_limit_requests`。 |
| `X-RateLimit-Remaining` | 当前 60 秒内，在本次请求之后剩余的请求数。批处理会计入每一项。 |
| `X-RateLimit-Reset` | Unix 时间，以整秒为单位，表示窗口中最旧的请求离开窗口的时间。 |

这些头只出现在 `POST /api/phoenix-mcp` 的 `200` JSON 和 SSE 响应中，以及它的批处理响应中。通知、协议错误、其他错误、DELETE、上下文和技能不会收到它们。禁用速率限制的密钥不会收到任何头。

### 达到限制时 {#limit-hit}

请求返回 `429`、`rate_limited` 和一个以秒为单位的 `Retry-After` 头，至少为 1。它是直到足够多的旧请求离开分钟或突发窗口的时间。`429` 不带有 `X-RateLimit` 头。

```json
{ "error": "rate_limited", "message": "Rate limit exceeded." }
```

在重试前等待 `Retry-After`。

相关：[密钥统计](guide:topic.adminApiKeys#key-stats)
