---
{"id": "topic.adminApiHealth", "title": "健康检查端点", "parent": "topic.adminApi", "order": 60, "keywords": ["健康", "检查", "扫描", "发现", "访问", "忽略", "排除"], "sectionKeywords": {"grant": ["同意", "延长", "结束", "expires_at", "healthNoGrant", "healthAdminOnly"], "scan": ["进度", "取消", "instance_id", "model", "摘要"], "report": ["发现", "覆盖范围", "新", "已解决", "已忽略", "可修复"], "finding": ["检查", "序列", "已修复", "仍存在", "预测", "重启", "queued_approval"], "ignores": ["忽略", "until_changed", "seven_days", "always"], "verdicts": ["判断", "推翻", "expected", "real", "verdict_by", "rule_severity", "triage", "healthVerdictInvalid"], "settings": ["阈值", "battery_high_days", "sections"], "exclusions": ["区域", "标签", "集成", "设备", "实体"], "places": ["常用登录地点", "忘记", "healthPlacesInvalid"], "translate": ["语言", "翻译", "healthTranslateFailed"]}, "covers": ["custom_components/phoenix_mcp/admin/health.py", "custom_components/phoenix_mcp/health/__init__.py", "custom_components/phoenix_mcp/health/agent.py", "custom_components/phoenix_mcp/health/battery.py", "custom_components/phoenix_mcp/health/context.py", "custom_components/phoenix_mcp/health/control.py", "custom_components/phoenix_mcp/health/findings.py", "custom_components/phoenix_mcp/health/fixes.py", "custom_components/phoenix_mcp/health/manager.py", "custom_components/phoenix_mcp/health/mesh.py", "custom_components/phoenix_mcp/health/plausible.py", "custom_components/phoenix_mcp/health/report.py", "custom_components/phoenix_mcp/health/scan.py", "custom_components/phoenix_mcp/health/scope.py", "custom_components/phoenix_mcp/health/sections.py", "custom_components/phoenix_mcp/health/silence.py", "custom_components/phoenix_mcp/health/store.py", "custom_components/phoenix_mcp/health/summary.py", "custom_components/phoenix_mcp/health/tidy.py", "custom_components/phoenix_mcp/health/template_checks.py", "custom_components/phoenix_mcp/health/reference_checks.py", "custom_components/phoenix_mcp/health/custom_code.py", "custom_components/phoenix_mcp/health/triage.py", "custom_components/phoenix_mcp/health/update_review.py", "custom_components/phoenix_mcp/health/unused.py", "custom_components/phoenix_mcp/health/security.py", "custom_components/phoenix_mcp/health/security_files.py", "custom_components/phoenix_mcp/health/security_fix.py", "custom_components/phoenix_mcp/health/webhook_fix.py", "custom_components/phoenix_mcp/health/outside.py", "custom_components/phoenix_mcp/health/geo.py", "custom_components/phoenix_mcp/health/apps.py", "custom_components/phoenix_mcp/health/core_changes.py", "custom_components/phoenix_mcp/health/notices.py", "custom_components/phoenix_mcp/health/series.py", "custom_components/phoenix_mcp/health/model.py"]}
---
这些端点运行{{label:settings.healthLabel}}。它扫描整个家庭而不更改任何内容，并对存在的问题排序。之后您或智能体可以修复它发现的问题，每次修复都需要单独审批。登录、错误正文和请求正文的工作方式见[管理 API](guide:topic.adminApi)。

每个端点都需要 Home Assistant 管理员。禁用{{label:settings.healthLabel}}后，访问、扫描、`check`、`fix`、`fixes`、`restart`、地点和翻译端点都返回 `conflict` 和 `adminError.healthDisabled`。对报告的 `DELETE` 也是如此。如果 Phoenix 尚未设置好{{label:settings.healthLabel}}，以上所有端点都返回 `service_unavailable` 和 `adminError.healthUnavailable`。

禁用{{label:settings.healthLabel}}后，报告的 `GET` 以及 `series`、`notes`、忽略、判断、设置和排除端点仍会照常响应。

紧急停止开关开启时，以下调用返回 `503`、`service_unavailable` 和 `adminError.serviceDisabled`：

- 访问的 `POST`，以及用 `PATCH` 延长访问
- 扫描的 `POST`
- `check`、`fix`、`fixes` 和 `restart`
- 翻译的 `POST`
- `notes`，因为集成可能从互联网获取说明

开启紧急停止开关还会取消正在运行的扫描（`reason` 为 `access_ended`），并结束所有健康访问。其他操作照常工作，例如读取报告、更改忽略和设置、忘记登录地点、清除结果以及结束访问。

## 健康访问 {#grant}

```
GET   /api/phoenix-mcp/admin/health/grant
POST  /api/phoenix-mcp/admin/health/grant
PATCH /api/phoenix-mcp/admin/health/grant
```

健康访问让健康检查智能体在一小时内读取整个家庭，护栏隐藏的内容除外。它只能为修复当前扫描的发现而更改内容，每次更改都等待您的审批。

`POST` 记录您的同意并开始您的访问；再次 `POST` 会替换它。`PATCH` 发送 `{"action": "extend"}` 延长一小时，最多到同意后八小时。`PATCH` 发送 `{"action": "end"}` 立即结束您的访问。您的访问结束时，Phoenix 会取消它仍在等待审批的所有请求。

每个请求都返回 `active`、`id`、`expires_at` 和 `scan`（正在运行的扫描进度，或 `null`）。如果 Home Assistant 不再把您列为有效的管理员，`POST` 返回 `forbidden` 和 `adminError.healthAdminOnly`。没有访问时延长会返回 `conflict` 和 `adminError.healthNoGrant`，未知的 `action` 返回 `invalid_request` 和 `adminError.healthActionInvalid`。

每位管理员各自开始自己的访问。您不再是管理员时，您的访问结束；Home Assistant 重启后访问仍保留，直到时间用完。

## 扫描 {#scan}

```
GET    /api/phoenix-mcp/admin/health/scan
POST   /api/phoenix-mcp/admin/health/scan
DELETE /api/phoenix-mcp/admin/health/scan
```

`POST` 以您的健康访问开始扫描。整个家庭同一时间只运行一个扫描，因此再次 `POST` 会返回正在运行的扫描的进度。

扫描结束时，由 AI 模型审阅发现并写一段简短摘要。Phoenix 使用 [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 设置中选择的模型。如果没有选择，或该账户已不存在，则使用您发送的 `instance_id` 和 `model`。两者都无法使用时，`POST` 返回 `conflict` 和 `adminError.healthNoModel`。扫描不会开始，您的健康访问也会结束。

发送 `language`（面板语言，例如 `zh-Hans`）时，模型用该语言写原因、成因和摘要；不发送时用英文。

`GET` 返回 `running` 和 `progress`，其中每个部分为 `waiting`、`running`、`done`、`off`、`timed_out`、`failed` 或 `cancelled`。

只有完成的扫描才会替换最近一次报告。如果您用 `DELETE` 取消扫描、AI 模型调用失败或健康访问结束，扫描会停止，`progress` 会给出 `reason`。取消或模型调用失败也会结束健康访问。

## 报告 {#report}

```
GET    /api/phoenix-mcp/admin/health/report
DELETE /api/phoenix-mcp/admin/health/report
```

`GET` 返回所有管理员共享的最近一次扫描。它不需要健康访问，禁用{{label:settings.healthLabel}}时也能使用。`scan` 包含扫描的运行时间，并在 `coverage` 中包含每个部分的结果。`summary` 包含模型的文字，其 `sent` 字段包含 Phoenix 发送给模型的扫描数据。

`failure` 说明最新一次扫描为何没有完成，包含 `reason` 和时间。它会一直保留，直到有扫描完成或您清除结果。`providers` 是已设置的 AI 提供商账户数量。扫描至少需要一个。

`DELETE` 为所有管理员清除所有扫描结果：发现、摘要、审阅和判断。已忽略的发现、排除项和设置会保留，Phoenix 会取消所有等待审批的修复。扫描运行期间，它返回 `conflict` 和 `adminError.healthScanRunning`。

每个发现都有 `ref`、`section`、`severity`（`high`、`medium`、`low`）、`problem`、`name`、`params`，以及 `fix` 或 `manual` 原因。

`GET` 按 Home Assistant 当前显示的样子完整返回三个字段：修复项的 `name` 和 `evidence.description`，以及失败集成的 `evidence.reason`。带上 `language`（例如 `?language=de`）时，如果 Home Assistant 有该语言的翻译，它们使用该语言，否则使用英文。

如果修复项的文字提到动作，`repair_actions` 会列出它们。这些动作看起来像实体 ID（例如 `light.turn_on`），但它们不是实体。

Home Assistant 重启后，在集成再次提出该修复项之前，`GET` 返回扫描时保存的修复项完整英文文字。

智能体和 AI 模型读取的是这些文字的存储副本，其中隐藏的实体、地址和路径已移除，长文本已缩短。如果存储的名称与 `name` 不同，`agent_name` 保存存储的名称。

Phoenix 会为您算好 `ignored`、`new`、`fixable` 和 `resolved`，其中 `resolved` 列出上次扫描不再发现的问题。第一次扫描之前，`GET` 返回 `"scan": null`。

`scan.triage` 说明由谁审阅了发现：`by` 为 `model`、`decision`，或无人审阅时为 `null`。它还包含 `model`、`judged`、`unjudged` 和 `causes`，其中每个原因包含 `cause` 及其涵盖的 `refs`。`sent` 是模型收到的内容。

在 `sent` 中，带有 `count` 的行代表同一类的这么多个发现，并附几个 `examples`。审阅用了多次调用时，`sent` 还包含 `calls`。

被审阅的发现带有 `verdict`（`expected`、`real`、`unsure`）、`verdict_by`（`admin`、`model`、`decision`）和 `triage`（模型自己的回答）。其 `severity` 是报告显示的严重程度；规则给出不同严重程度时会出现 `rule_severity`。

`control` 部分的发现完全来自模型。`scan.control_review` 包含该 `model`、它审阅的实体数 `judged`，以及模型收到的内容 `sent`。没有模型能审阅时，`coverage.control` 为 `skipped`，`reason` 为 `no_model` 或 `model_answer`。

家中没有可检查的 Zigbee、Thread、Matter 或 Z-Wave 网络时，`coverage.radio` 为 `skipped`，`reason` 为 `no_radio`。

`scan.language` 是模型写作使用的语言。

如果审阅已翻译成您添加的 `language`，`translation` 包含该译文。它有 `model`，以及 `texts`（每条原文及其译文）。`total` 是发送的条数，`kept` 是译文保留了所有数字、实体 ID 和项目名称的条数。`texts` 不包含其余条目，因此请对这些条目显示原文。

## 翻译 {#translate}

```
POST   /api/phoenix-mcp/admin/health/translate
```

带 `language` 的 `POST` 把上次扫描的原因、成因和摘要翻译成该面板语言，使用与扫描相同的模型。它需要您的健康访问，并返回 `translation`。Phoenix 会保留译文到下次扫描。再次请求，或请求审阅本身的语言，都不会向模型发送任何内容。

它返回 `conflict` 和：

- 没有健康访问时：`adminError.healthNoGrant`
- 扫描运行时：`adminError.healthScanRunning`
- AI 模型没有为上次扫描写任何内容时：`adminError.healthNoTextToTranslate`
- 没有模型时：`adminError.healthNoModel`

第一次扫描之前返回 `not_found` 和 `adminError.healthNothingToTranslate`。模型失败时返回 `service_unavailable` 和 `adminError.healthTranslateFailed`，且不保留任何内容。

## 单个发现 {#finding}

```
POST /api/phoenix-mcp/admin/health/findings/{ref}/check
POST /api/phoenix-mcp/admin/health/findings/{ref}/fix
POST /api/phoenix-mcp/admin/health/fixes
POST /api/phoenix-mcp/admin/health/restart
GET  /api/phoenix-mcp/admin/health/findings/{ref}/series
GET  /api/phoenix-mcp/admin/health/findings/{ref}/notes
```

`check` 重新扫描该发现所在的部分并返回 `status`：`fixed` 或 `remains`。该部分已禁用，或 Phoenix 无法读取其全部内容时，它返回 `null` 并保留原状态。它需要您的健康访问。未知的 `ref` 返回 `not_found` 和 `adminError.healthFindingNotFound`。

`series` 返回发现图表背后的历史记录。它的 `kind` 说明是哪种历史记录：

- `battery`：每日电量、到空电量的 `projection` 以及 `replacements`。
- `reading`，用于读数卡住或超出常见范围的读数：以 `points` 给出读数和 `unit`。对于超出范围的读数，`limits` 还会给出该范围的最低值和最高值。
- `availability`，用于掉线或离线设备：`start` 到 `end` 之间的离线 `spells`。
- `rate`，用于占满数据库的实体：以 `points` 给出每小时状态的 `count`。

对于有关待安装更新的发现，`notes` 返回 Home Assistant 在安装该更新前显示的内容，Phoenix 在您请求时读取它。在返回内容中，`notes` 是 Markdown 格式的发行说明，`url` 是发行链接，`messages` 列出更新的集成要求的步骤。

对于其他发现，`notes` 只返回它的 `ref`。Phoenix 从不把发行说明与发现一起保存，因此读取发现的智能体看不到它们。

`fix` 以您的健康访问，把无需选择的修复加入队列。例如绘制 Zigbee 网状网络地图、启用 Zigbee2MQTT 的离线报告、删除遗留实体，以及把唯一保存的 Thread 网络设为首选。保存了多个 Thread 网络时，由智能体选择。

`fix` 返回 `outcome` 以及已排队审批的 `approval_id`。修复等待审批时，`outcome` 为 `pending_approval`。如果修复已在等待，`fix` 会再次返回该审批的 `approval_id`，而不会排入第二个。报告会把该审批作为该发现的 `queued_approval` 列出。

如果 Phoenix 无法把修复加入队列，`fix` 返回 `conflict` 和以下键之一：

- `adminError.healthFixHidden`：护栏隐藏了该发现的设备或实体。
- `adminError.healthFixNeedsAgent`：该发现没有修复方式，或其修复需要健康检查智能体，例如需要做出选择。
- `adminError.healthFixChanged`：Phoenix 无法准备该修复，可能是因为问题在扫描后发生了变化。请对该发现运行 `check`。
- `adminError.healthFixQueueFull`：您的健康访问等待中的请求数已达上限。`message_params.max` 给出该数量。
- `adminError.healthFixRefused`：修复因其他原因被拒绝，例如另一条护栏或该发现的当前状态。

在 Phoenix MCP Pro 中，有些修复会写入由您选择的替代项。这些修复的 `choose` 为 `true`，并在 `choices` 中列出替代项。请在请求正文中把其中一个作为 `choice` 发送。

如果没有发送列出的 `choice`，或者对没有可选项的修复发送了 `choice`，`fix` 会以 `invalid_request` 和 `adminError.healthChoiceInvalid` 响应。智能体不能发送选择。

`fixes` 接收 `refs`，即同一类、共享同一修复的发现，例如遗留实体或只有一个建议区域的设备。它按批量上限用尽量少的审批把该修复加入队列。它返回 `queued`，其中列出每个审批及其 `outcome`、`approval_id` 和 `count`。

如果 `refs` 不是包含一个或多个 ref 的列表，`fixes` 返回 `invalid_request` 和 `adminError.healthRefsInvalid`。如果这些发现没有共享的修复，它返回 `conflict` 和 `adminError.healthGroupNoFix`。如果任一 ref 不在当前报告中，它不会排队任何修复，并返回 `not_found` 和 `adminError.healthFindingNotFound`。

`restart` 把已批准的修复留下的待重启排入队列，例如重新安装集成之后。它需要您的健康访问。它返回 `outcome` 和 `approval_id`。

如果重启已在等待，`restart` 会再次返回该重启的 `approval_id`，而不会排入第二个。如果没有待重启，`restart` 返回 `conflict` 和 `adminError.healthNoRestartPending`。如果 Phoenix 无法把重启加入队列，`restart` 会像 `fix` 一样返回 `conflict`，以及 `adminError.healthFixQueueFull` 或 `adminError.healthFixRefused`。

## 忽略 {#ignores}

```
PUT    /api/phoenix-mcp/admin/health/ignores/{ref}
DELETE /api/phoenix-mcp/admin/health/ignores/{ref}
```

`PUT` 将 `mode` 设为 `until_changed`、`seven_days` 或 `always`，为所有管理员隐藏一个发现。`DELETE` 会让它重新显示。其他模式返回 `invalid_request` 和 `adminError.healthIgnoreModeInvalid`。

忽略生效期间，Phoenix 会拒绝该发现的任何修复。`fix` 返回 `conflict` 和 `adminError.healthFixRefused`，`fixes` 把 `outcome` 报告为 `denied`。

`DELETE` 之后，Phoenix 会立即重新允许该修复。如果忽略自行结束，Phoenix 会在下一次扫描之后，或您再次开启健康访问时重新允许该修复。

## 判断 {#verdicts}

```
PUT    /api/phoenix-mcp/admin/health/verdicts/{ref}
DELETE /api/phoenix-mcp/admin/health/verdicts/{ref}
```

`PUT` 将 `verdict` 设为 `expected` 或 `real`，即为所有管理员推翻审阅结果。该发现的 `severity` 会变回规则给出的严重程度。其他判断值返回 `invalid_request` 和 `adminError.healthVerdictInvalid`。未知的发现，或有关护栏隐藏的实体的发现，返回 `not_found`。

`DELETE` 移除管理员的判断，让审阅的判断重新生效。

## 设置 {#settings}

```
GET /api/phoenix-mcp/admin/health/settings
PUT /api/phoenix-mcp/admin/health/settings
```

这些端点读取和更新扫描排序所用的阈值、`sections` 中每个部分的开关，以及 `security_enabled` 中的安全检查开关。它们还读取和更新为扫描审阅和健康检查智能体选定的账户和模型。

`PUT` 只更改它发送的字段。超出范围或类型错误的值会恢复为默认值，且不报错。在 `sections` 和 `security_enabled` 中，除 `false` 以外的任何值都会启用开关。`outside` 部分是例外：只有 `true` 才会启用它。

| 设置 | 默认值 | 范围 |
|---|---|---|
| `battery_high_days` | 14 | 1 到 365 |
| `battery_medium_days` | 60 | 1 到 730 |
| `battery_empty_level` | 10 | 0 到 50 |
| `offline_grace_minutes` | 60 | 5 到 10080 |
| `automation_idle_days` | 90 | 0 到 3650，0 表示禁用 |
| `database_window_days` | 1 | 1 或 7 |
| `sections` | 除 `outside` 外全部启用 | 每个部分名称为 `true` 或 `false`，省略的名称保持当前开关 |
| `security_enabled` | `true` | `true` 或 `false` |
| `instance_id` | 空 | AI 提供商账户 ID；为空表示使用 {{label:shell.agentChat}} 的账户 |
| `model` | 空 | 该账户的模型；为空表示使用账户的默认模型 |

## 排除 {#exclusions}

```
GET /api/phoenix-mcp/admin/health/exclusions
PUT /api/phoenix-mcp/admin/health/exclusions
```

`GET` 和 `PUT` 使用扫描跳过的 `areas`、`labels`、`integrations`、`devices` 和 `entities` 列表。`PUT` 会替换全部五个列表，因此请发送您想保留的每个列表。排除项跟随当前成员关系，因此您之后添加到被排除区域的设备也会被扫描跳过。

## 常用登录地点 {#places}

```
GET /api/phoenix-mcp/admin/health/places
POST /api/phoenix-mcp/admin/health/places
```

`GET` 在 `users` 中列出每位用户记住的公网登录地址，含 `user_id`、`name` 和 `places`。每个地点有 `address` 和最近一次 `seen`。`learned` 说明第一次扫描是否已经学习过它们。

安全检查和 `outside` 部分都启用时，地点还可能带有 `location`，包含其 `country` 代码、`network` 所有者和 `asn`。

`POST` 用于忘记地点。发送 `user_id` 和 `address` 忘记一个地址，只发送 `user_id` 忘记该用户的全部地址。空请求体会忘记所有地点并重新开始学习。`POST` 返回更新后的列表，并在 `forgotten` 中给出删除的地址数。

只有 `address` 而没有 `user_id` 时返回 `invalid_request` 和 `adminError.healthPlacesInvalid`。忘记地点不需要审批，因为它只改变 Phoenix 自己的记录。

## 审批所需的剩余时间 {#approval-messages}

如果您的健康访问剩余不足 2 分钟，批准修复会返回 `conflict` 和 `adminError.approvalHealthEnding`，Phoenix 会取消该请求而不运行它。

有些修复需要您的健康访问剩余更多时间才能批准：

- 绘制 Zigbee 或 Matter 网络图，或重新加载集成：7 分钟
- 启用 Zigbee2MQTT 的离线报告：5 分钟
- Z-Wave 修复、重新问询设备或来自“{{label:health.sectionRepairs}}”的修复：4 分钟

请在批准前延长您的访问。
