---
{ "id": "topic.healthSecurity", "title": "安全检查", "parent": "workspace.health", "order": 12, "keywords": ["安全", "安全检查"], "sectionKeywords": { "checks": ["登录失败", "封禁", "多重身份验证", "管理员", "访问令牌", "新用户", "受信任网络", "受信任代理", "Webhook", "未加密 HTTP", "在线监控", "secrets.yaml", "YAML 中的密码", "直通模式", "OAuth", "MESA 关闭"], "sign-in-places": ["位置", "国家", "网络所有者", "DB-IP", "新地点", "数据中心", "VPN", "Tailscale", "代理", "隧道", "转发头", "反向代理", "X-Forwarded-For", "忘记地点"], "repairs": ["撤销密钥", "删除登录", "删除令牌", "开启 MESA", "仅限本地", "修复"] } }
---
开启[安全检查](guide:window.settingsHealth#security)后，每次扫描还会检查谁能登录 Home Assistant、从哪里登录，以及能通过什么方式访问它。智能体可以解释安全发现，但[审阅](guide:window.healthSummary#review)从不对安全发现给出判断。

## 检查内容 {#checks}

- {{label:health.sectionSignin}}：登录失败及其地址、多次登录失败后不封禁地址，以及未使用多重身份验证的管理员。它还报告超过三位管理员，以及来自新公网地址的登录。
- {{label:health.sectionAccess}}：90 天未使用或曾从家庭网络外使用的长期访问令牌。它还报告自上次扫描以来新增的用户和管理员、最近 30 天新增的集成，以及频繁重启。
- {{label:health.sectionExposure}}：通过受信任网络登录、超出代理所需的受信任代理范围，以及对互联网开放的 Webhook 触发器。它还报告使用未加密 HTTP 的外部地址，以及缺少外部在线监控。
- {{label:health.sectionSecrets}}：直接写在 YAML 文件中的密码、密钥和令牌，以及包含用户名和密码的网址。发现会显示文件、行号和键名，从不显示值。
- {{label:health.sectionPhoenix}}：90 天未使用的 Phoenix 自身密钥和 OAuth 登录、没有到期日期的直通模式密钥，以及关闭的 MESA。

## 登录地点 {#sign-in-places}

第一次扫描只学习每位用户从哪里登录而不报告，并把这些公网地址保存为该用户的常用登录地点。此后，来自任何其他公网地址的登录，Phoenix 会作为新地点报告一次，它也随之成为常用地点。

如果你不认识某个新地点，请选择 **{{label:health.placesForgetPlace}}**。之后只要扫描发现有会话在使用它，Phoenix 就会再次报告。

开启[{{label:health.sectionOutside}}](guide:window.settingsHealth#sections)后，每个公网地址都会显示所在国家和网络所有者。Phoenix 从不查询你家庭网络或 Tailscale 网络内部的地址。

新的登录地点，或从家庭网络外使用的令牌，在以下任一情况下列为“{{label:health.severityHigh}}”：

- 它位于你家所在国家以外的国家，且没有任何常用登录地点位于该国家。
- 它位于数据中心、云或 VPN 网络上，且没有任何常用登录地点使用该网络。

如果登录经过代理应用（例如隧道）到达 Home Assistant，Home Assistant 可能只看到代理的地址。这种情况下，Phoenix 无法知道任何人从哪里登录。

要解决这个问题，请前往 **设置** > **系统** > **网络** > **HTTP 服务器**。在 **反向代理** 下，开启 **信任 X-Forwarded-For**，并把代理的地址添加到 **信任的代理**。在较旧的 Home Assistant 版本中，请在 YAML 配置的 `http:` 下设置 `use_x_forwarded_for` 和 `trusted_proxies`。

## 修复 {#repairs}

部分安全发现带有修复，修复会等待你的批准：

- **{{label:health.revokeKey}}**：用于未使用的 Phoenix 访问密钥
- **{{label:health.removeSignIn}}**：用于未使用的 OAuth 登录
- **{{label:health.deleteToken}}**：用于未使用的长期访问令牌
- **{{label:health.turnOnMesa}}**：用于 MESA 已关闭时
- **{{label:health.makeLocalOnly}}**：用于对互联网开放的 Webhook 触发器

修复运行前，Phoenix 会再次确认该密钥、登录或令牌仍未被使用。Assist、语音智能体、AI Task 或 Decisions 实体使用的密钥永远不会得到修复。

没有到期日期的直通模式密钥没有修复，因为密钥的到期日期在创建后无法更改。请创建一个带到期日期的新密钥，把应用改用新密钥，然后撤销旧密钥。
