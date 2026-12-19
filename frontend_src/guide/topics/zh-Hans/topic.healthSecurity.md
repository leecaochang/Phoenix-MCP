---
{ "id": "topic.healthSecurity", "title": "安全检查", "parent": "workspace.health", "order": 12, "keywords": ["安全", "安全检查"], "sectionKeywords": { "checks": ["登录失败", "封禁", "多重身份验证", "管理员", "访问令牌", "新用户", "受信任网络", "受信任代理", "Webhook", "未加密 HTTP", "在线监控", "secrets.yaml", "YAML 中的密码", "直通模式", "OAuth", "应用", "加载项", "保护模式", "Docker API", "AppArmor", "端口", "自定义集成", "取代", "WebSocket 命令", "中间件", "登录提供方", "已移除", "Marketplace", "HACS", "警报"], "sign-in-places": ["位置", "国家", "网络所有者", "DB-IP", "新地点", "数据中心", "VPN", "Tailscale", "代理", "隧道", "转发头", "反向代理", "X-Forwarded-For", "忘记地点"], "repairs": ["吊销密钥", "撤销密钥", "删除登录", "删除令牌", "仅限本地", "开启保护", "修复", "移除受信任网络", "移到机密", "移除地址", "Pro"] } }
---
开启[安全检查](guide:window.settingsHealth#security)后，每次扫描还会检查谁能登录 Home Assistant、从哪里登录，以及能通过什么方式访问它。智能体可以解释安全发现，但[审阅](guide:topic.healthReview#verdicts)从不对安全发现给出判断。

## 检查内容 {#checks}

- {{label:health.sectionSignin}}：登录失败及其地址、从不因多次登录失败而封禁地址的设置，以及未使用多重身份验证的管理员。它还报告超过三位管理员，以及来自新公网地址的登录。
- {{label:health.sectionAccess}}：90 天未使用或曾从家庭网络外使用的长期访问令牌。它还报告新用户、新管理员、最近 30 天新增的集成，以及频繁重启。
- {{label:health.sectionExposure}}：通过受信任网络登录、超出代理所需的受信任代理范围，以及对互联网开放的 Webhook 触发器。它还报告使用未加密 HTTP 的外部地址，以及未发现外部在线监控的情况。
- 语音助手，归在{{label:health.sectionExposure}}下报告：助手可以访问的门锁、警报面板、门、车库门、大门、摄像头和警笛。
- {{label:health.sectionSecrets}}：包含用户名和密码的网址，以及写在 YAML 文件中的密码、密钥和令牌（包括已注释掉的行）。
- {{label:health.sectionPhoenix}}：90 天未使用的 Phoenix 自身密钥和 OAuth 登录，以及没有到期日期的直通模式密钥。它还会报告针对已不存在的实体、设备或区域的护栏。
- {{label:health.sectionApps}}：关闭了保护模式或 AppArmor 的应用，以及能管理 Supervisor 和其他应用的应用。它还报告在家庭网络上开放、但不使用 Home Assistant 登录的应用端口。
- {{label:health.sectionCoreChanges}}：取代内置集成或应答 Home Assistant 自身 WebSocket 命令的自定义集成。它还报告添加登录方式、取代登录功能的代码，或能看到 Home Assistant 网页服务器每个请求的自定义集成。
- {{label:health.sectionNotices}}：Marketplace 已从其商店移除的集成、仪表盘卡片和主题，以及 Home Assistant 关于您所用集成的警报。

“{{label:health.sectionCoreChanges}}”还会报告自定义集成添加的内容：

- 无需 Home Assistant 登录即可使用的网址和 Webhook。
- 代替您能读到的源文件运行的代码，例如没有源文件的编译文件。
- 从 git 仓库或网址而不是 Python 软件包索引安装的软件包。

Phoenix 也会报告自己的网址，合为一条低严重性发现。它会说明每个网址由什么保护：Phoenix 访问密钥、您对 OAuth 登录的批准，或者无需保护，因为该网址只说明如何连接。Phoenix 无法识别为自己的网址，会得到与其他集成的网址相同的发现。

{{label:health.sectionSignin}}还会检查壁挂面板、平板电脑，以及 MQTT 集成登录 Mosquitto 应用所用的账户。凡是以管理员身份，或以可从家庭网络外登录的用户身份登录的，都会报告。

Webhook 发现会显示 Webhook ID，机密发现会按原样显示每一行。智能体看不到 Webhook ID 和这些行，只能看到行号和键名。审阅不会收到任何安全发现。

{{label:health.sectionExposure}}还会检查 `www` 文件夹，因为任何人无需登录就能下载其中的文件。它会报告其中的高风险文件，例如配置文件、数据库、备份和密钥。

它还会报告 `www` 文件夹中 Home Assistant 里没有任何内容使用的文件，例如旧图片，每个文件夹一项发现。

它还会报告由集成、实体或自动化使用、但没有仪表板显示的 `www` 文件，例如自动化保存的快照。这些文件正在使用，但任何人仍然可以下载它们，因此每个文件夹一项{{label:health.severityLow}}发现。

如果整台机器重新启动过（例如停电后），“{{label:health.sectionAccess}}”中该次重启的条目会显示“{{label:health.runHostRestarted}}”。

Home Assistant 2026.12 及更高版本会记录长期访问令牌的每次使用。在更早的版本中，Phoenix 无法判断令牌是否未使用或曾从家庭网络外使用。它将这些令牌计为{{label:health.coverageNotCheckedLabel}}。

“{{label:health.sectionCoreChanges}}”还会报告从其他网站加载代码的仪表盘资源、在 `configuration.yaml` 中设置的额外前端模块和自定义面板。这些代码能做查看该页面的人能做的任何事。

如果地址没有指定固定版本，或使用普通 HTTP，即使家里没有人改动，代码也可能发生变化。这样的发现级别为{{label:health.severityMedium}}；地址通过 HTTPS 指定了固定版本的，级别为{{label:health.severityLow}}。发现中显示的地址不含任何用户名、密码或查询字符串。

语音助手的发现会列出能访问该实体的每个助手：Assist、通过 Home Assistant Cloud 的 Alexa 或 Google Assistant，或 HomeKit 桥接。只有在您的 Home Assistant Cloud 订阅有效且该助手已开启时，Alexa 和 Google Assistant 才算在内。

如果您希望某个助手能访问该实体，请选择 **{{label:health.ignore}}**。如果您选择 **{{label:health.ignoreUntilChanged}}**，当另一个助手能访问它时，这个发现会再次出现。

Phoenix 只在您的集成和配置文件中查找在线监控。如果您使用的监控服务在两处都没有出现，请在有关在线监控的发现上选择 **{{label:health.ignore}}**。

## 应用和自定义集成 {#apps}

关闭保护模式后，请求完全硬件访问权限、Docker API 或主机进程的应用就能使用它们，因此该发现列为“{{label:health.severityHigh}}”。如果应用没有请求其中任何一项，该发现列为“{{label:health.severityLow}}”，因为以后的更新可能会加上它们。

没有 Supervisor 的安装没有应用，因此扫描会跳过“{{label:health.sectionApps}}”。

如果自定义集成取代了内置集成，发现会链接到内置集成的页面。它还会说明两者是否有共同的代码负责人，让您判断它们是否属于同一个项目。

只要取代它的集成还装着，Home Assistant 对内置集成的修复就不会到达您这里。要保留这个取代，请在[{{label:health.scopeTitle}}](guide:window.healthScope)中为它选择 **{{label:health.scopeExcluded}}**。之后每次扫描都会跳过该集成及其包含的所有内容。

作者不再维护某个存储库，或它违反商店规则时，商店会将其移除。它仍然装着，但不再获得修复，因此该发现列为“{{label:health.severityMedium}}”，并给出商店的理由。

如果 Marketplace 把某个存储库标记为严重，Marketplace 会卸载它。该存储库的发现列为“{{label:health.severityHigh}}”，请检查是否有内容用到了它。

安全检查开启时，商店移除和警报显示在“{{label:health.sectionNotices}}”下，而不是“{{label:health.sectionRepairs}}”下。

## 登录地点 {#sign-in-places}

第一次扫描只学习每位用户从哪里登录而不报告，并把这些公网地址保存为该用户的常用登录地点。此后，来自任何其他公网地址的登录，Phoenix 会作为新地点报告一次，它也随之成为常用地点。

如果您不认识某个新地点，请选择 **{{label:health.placesForgetPlace}}**。下一次发现有会话使用该地址的扫描会再次报告它。

开启[{{label:health.sectionOutside}}](guide:window.settingsHealth#sections)后，每个公网地址都会显示所在国家和网络所有者。Phoenix 从不查询您家庭网络或 Tailscale 网络内部的地址。IP 地理位置数据由 [DB-IP](https://db-ip.com) 提供。

新的登录地点，或从家庭网络外使用的令牌，在以下任一情况下列为“{{label:health.severityHigh}}”：

- 它位于您家所在国家以外的国家，且没有任何常用登录地点位于该国家。
- 它位于数据中心、云或 VPN 网络上，且没有任何常用登录地点使用该网络。

两种情况都需要开启 [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections)，因为它们使用 DB-IP 位置数据。

如果登录经过代理应用（例如隧道）到达 Home Assistant，Home Assistant 可能只看到代理的地址。这种情况下，Phoenix 无法知道任何人从哪里登录。

要解决这个问题，请前往 **设置** > **系统** > **网络** > **HTTP 服务器**。在 **反向代理** 下，开启 **信任 X-Forwarded-For**，并把代理的地址添加到 **信任的代理**。在较旧的 Home Assistant 版本中，请在 YAML 配置的 `http:` 下设置 `use_x_forwarded_for` 和 `trusted_proxies`。

## 修复 {#repairs}

部分安全发现带有修复，修复会等待您的审批：

- **{{label:health.revokeKey}}**：用于未使用的 Phoenix 访问密钥
- **{{label:health.removeSignIn}}**：用于未使用的 OAuth 登录
- **{{label:health.deleteToken}}**：用于未使用的长期访问令牌
- **{{label:health.makeLocalOnly}}**：用于对互联网开放的 Webhook 触发器
- **{{label:health.protectApp}}**：用于关闭了保护模式的应用

如果应用正在运行，**{{label:health.protectApp}}** 会重启它，因为 Supervisor 在应用启动时才应用保护模式。

[Phoenix MCP Pro](guide:topic.pro) 新增了三项会更改您的 YAML 配置的修复：

- **{{label:health.removeTrustedNetworks}}**：用于通过受信任网络登录
- **{{label:health.moveToSecrets}}**：用于写在 YAML 文件中的密码或密钥
- **{{label:health.removeAddress}}**：用于在您的 YAML 配置中从其他网站加载的代码

在 Pro 中，**{{label:health.makeLocalOnly}}** 也适用于 `configuration.yaml` 所包含文件中的自动化。

**{{label:health.removeTrustedNetworks}}** 和 **{{label:health.removeAddress}}** 在 Home Assistant 重启后生效。移除受信任网络后，这些网络上的设备需要用密码登录。**{{label:health.moveToSecrets}}** 无法从{{label:shell.tabChanges}}还原，因为 Phoenix 从不保留这些值的副本。

修复运行前，Phoenix 会再次确认其发现仍然成立，如果不再成立，就跳过这次修复。

Phoenix 从不为语音助手、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}或{{label:settings.aiDecisionsHeading}}实体使用的密钥提供修复。

没有到期日期的直通模式密钥没有修复，因为密钥的到期日期在创建后无法更改。请改为创建一个带到期日期的新密钥，并把它交给使用旧密钥的客户端。然后吊销旧密钥。

护栏的发现同样没有修复。如果该项目有了新 ID，请在[{{label:shell.tabGuardrails}}](guide:workspace.guardrails)中重新为它设置护栏，然后移除旧的护栏。
