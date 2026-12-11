---
{"id": "topic.adminApiRules", "title": "规则端点", "parent": "topic.adminApi", "order": 32, "keywords": ["规则 API", "护栏 API", "全局规则", "允许", "确认", "read_only", "hide"], "sectionKeywords": {"shared": ["rulesUnreadable", "rulesSaveFailed", "503", "审计日志"], "list-rules": ["规则", "无法读取", "integration_names", "area_names"], "set-rule": ["层级", "模式", "ruleLevelInvalid", "ruleModeInvalid", "entities", "devices", "areas", "integrations", "domains"], "clear-rules": ["全部移除", "初始规则"], "effective-rule": ["rules-effective", "entity_id", "device_id", "继承", "适用哪条规则", "deviceNotFound"]}, "covers": ["custom_components/phoenix_mcp/admin/rules.py", "custom_components/phoenix_mcp/rules.py"]}
---
这些端点读取和更改[护栏](guide:workspace.guardrails)，API 称之为规则。它们适用于每个访问密钥。登录、错误正文和请求体见[管理 API](guide:topic.adminApi)。

相关：[错误](guide:topic.adminApi#errors)、[请求体](guide:topic.adminApi#bodies)

## 所有规则端点通用 {#shared}

规则是 `allow`、`confirm`、`read_only` 或 `hide` 之一。每条规则设在五个层级之一：`entities`、`devices`、`areas`、`integrations` 或 `domains`。实体遵循最具体且有规则的层级的规则。如果没有任何层级有规则，实体为 `allow`。

如果 Home Assistant 把某个开关转换成了另一种类型，而新实体的规则更严格，该开关也会遵循新实体的规则。自己设有规则的开关只遵循自己的规则。

如果您重命名实体，它的规则会跟着它。

更改规则的端点可能返回这些错误：

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 503 | `service_unavailable` | `adminError.rulesUnreadable` | Phoenix 无法读取护栏文件。消息说明如何修复。 |
| 503 | `service_unavailable` | `adminError.rulesSaveFailed` | Phoenix 无法保存更改，因此之前的规则仍然适用。 |

每次更改都会添加一条带有请求路径的审计日志条目，除非您的日志设置将其排除。

## 列出规则 {#list-rules}

```
GET    /api/phoenix-mcp/admin/rules
```

响应是 `{ rules, unreadable, integration_names, area_names }`。`rules` 为每个层级包含一个对象，把 ID 映射到它的规则。实体按实体 ID 列出。

`integration_names` 把每个提供实体或设有规则的集成的域映射到集成名称，例如 `hue` 对应 `Philips Hue`。`area_names` 把每个区域 ID 映射到区域名称。

如果 Home Assistant 不再列出某个实体，它的规则会显示在已存储的键下，您可以用这个键更改或移除它。

`unreadable` 为 `null`，或在 Phoenix 无法读取护栏文件时为一条消息。在您修复文件之前，Phoenix 会对智能体隐藏每个实体，就像它的模式是 `hide`，并拒绝对规则的任何更改。

## 设置或移除规则 {#set-rule}

```
PUT    /api/phoenix-mcp/admin/rules/{level}/{id}
DELETE /api/phoenix-mcp/admin/rules/{level}/{id}
```

`PUT` 为一个层级上的一个 ID 设置规则。发送 `{"mode": "confirm"}`，填入您要的规则。`DELETE` 移除规则。该 ID 之后遵循更宽泛层级的规则，如果没有任何层级有规则，则为 `allow`。

使用与层级相符的 ID：实体、设备或区域 ID，集成的域（例如 `hue`），或实体域（例如 `light`）。响应是 `{ level, key, mode }`。移除之后，`mode` 为 `null`。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.ruleLevelInvalid` | `level` 不是这五个层级之一。 |
| 400 | `invalid_request` | `adminError.ruleModeInvalid` | `mode` 缺失，或不是这四种规则之一。 |
| 400 | `invalid_request` | `adminError.badEntityId` | 实体 ID 格式错误。 |
| 400 | `invalid_request` | `adminError.badDomain` | 域格式错误。 |
| 400 | `invalid_request` | `adminError.integrationNameInvalid` | 集成的域格式错误。 |
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | ID 太长。 |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | ID 含有 ID 不能有的字符。 |

## 移除所有规则 {#clear-rules}

```
DELETE /api/phoenix-mcp/admin/rules
```

`DELETE` 移除每条规则，包括把锁和警报控制面板设为 `confirm` 的两条初始规则。响应是 `{ rules, unreadable }`，且 `rules` 中的每个层级都是空对象。如果 Phoenix 无法读取护栏文件，它会以 `adminError.rulesUnreadable` 拒绝请求。请改用[清除数据](guide:topic.adminApiSettings#wipe)中的 `wipe_rules`。

## 查找实体的规则 {#effective-rule}

```
GET    /api/phoenix-mcp/admin/rules-effective?entity_id={entity_id}
GET    /api/phoenix-mcp/admin/rules-effective?device_id={device_id}
```

实体的响应是 `{ entity_id, mode, level, key, inherited }`，设备的是 `{ device_id, mode, level, key, inherited }`。设备依次采用设备本身、其主设备、其区域或其集成上设置的第一条规则。

`level` 和 `key` 指明规则设在哪里，没有任何层级有规则时两者都是 `null`。如果护栏文件无法读取，`mode` 为 `hide`，`level` 为 `unreadable`。

`inherited` 有相同的 `mode`、`level` 和 `key` 字段。它显示如果该实体或设备自己没有规则，会适用的规则。

| 状态 | `error` | `message_key` | 条件 |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badEntityId` | `entity_id` 缺失或格式错误。 |
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | `device_id` 太长。 |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | `device_id` 含有 ID 不能有的字符。 |
| 404 | `not_found` | `adminError.deviceNotFound` | 没有设备具有该 ID。 |
