---
{ "id": "topic.footprint", "title": "Phoenix 安装和连接的内容", "parent": "topic.security", "order": 10, "keywords": ["清单", "占用", "依赖", "供应链", "出站", "防火墙"], "sectionKeywords": { "code": ["PyPI", "Python 包", "Babel", "maxminddb", "MaxMind", "依赖项"], "contacts": ["互联网", "出站", "主机", "遥测", "使用情况报告", "OSV", "DB-IP"], "health-reads": ["登录", "长期访问令牌", "机密", "YAML"], "shared-process": ["受损的包", "恶意包", "信任"] } }
---
Phoenix 需要两个 Python 包，并且只连接少数几个地方。请检查这些包。如果您限制出站流量，请在防火墙中放行这些地方。

相关：[哪些数据会离开您的家](guide:topic.security#leaves-home)、[什么存储在哪里](guide:topic.security#stored)

## 您安装的代码 {#code}

您从 Phoenix 的 GitHub 存储库安装它，可以通过 [Marketplace](guide:topic.install#marketplace) 安装。

Phoenix 使用 PyPI 上的以下 Python 包：

- Babel：Phoenix 报告状态时，用它以您的语言写出数字。在 [Phoenix MCP Pro](guide:topic.pro) 中，它还用来查出健康检查修复要设置的国家和货币。
- maxminddb：MaxMind 的开源位置数据库读取器，用来查出登录所用 IP 地址的国家和网络。只有[安全检查](guide:topic.healthSecurity)查询地址时，Phoenix 才会加载它。

Home Assistant OS 和 Home Assistant Container 已为 Home Assistant 自己的集成包含 Babel。只要这个副本足够新，Phoenix 就使用它。否则，或在其他安装方式上，Home Assistant 会为 Phoenix 安装它。

Home Assistant 只为 Phoenix 安装 maxminddb，并且正好是 Phoenix 要求的版本。maxminddb 的新版本只会随 Phoenix 的更新到达您这里。

“{{label:settings.agentcliGlobalLabel}}”（用于 {{label:shell.agentChat}}）或“{{label:settings.injectLabel}}”启用时，Home Assistant 会在每个页面上为每位登录的人加载一个 Phoenix 脚本。对于不是管理员的人，这个脚本不显示任何内容，并会删除该浏览器中留下的 {{label:shell.agentChat}} 对话。

Phoenix 本身从不下载代码。当您批准更新来自 Marketplace 的集成，或在 [Phoenix MCP Pro](guide:topic.pro) 中批准重新安装时，Marketplace 会下载该集成。Phoenix 下载的文件只包含数据，例如安全检查的位置数据。Phoenix 只读取这些数据，从不运行它们。

## Phoenix 连接到哪里 {#contacts}

Phoenix 没有自己的服务器，不发送使用情况报告，也不检查更新。Home Assistant 会通过 Marketplace 告诉您有新版本。

运行时，Phoenix 只连接以下地方：

- 您添加的每个账户的 AI 提供商，使用该提供商的地址。
- ESPHome 集成所用的 ESPHome Device Builder，它在您的网络中。
- 应用通过 OAuth 登录时为自己指定的网址。管理员打开登录请求后，Phoenix 会从那里读取应用的名称。Phoenix 只连接公网地址，从不连接您网络内部的地址。

{{label:settings.healthLabel}}中的{{label:health.sectionOutside}}默认关闭。启用后，Phoenix 还会连接以下地方：

- `www.home-assistant.io`，用于 Home Assistant 的发行说明。
- `raw.githubusercontent.com`，用于 HACS 已移除存储库列表。
- `api.osv.dev`，用于已知漏洞。Phoenix 会把自定义集成所用 Python 软件包的名称和版本发送给它。
- `download.db-ip.com`，用于位置数据，在安全检查扫描或{{label:health.placesTitle}}列表有地址需要查询时连接。Phoenix 每月最多下载一次这些数据。下载失败时，Phoenix 会在第二天重试。

即使{{label:health.sectionOutside}}已禁用，每次{{label:settings.healthLabel}}扫描也会读取待安装更新的发行说明（Home Assistant Core 除外）。决策提供商已判断过的版本不再读取。发行说明由 Home Assistant 的更新实体提供，有些会先下载，例如 Marketplace 从 GitHub 下载。

安装或更新 Phoenix 还需要访问 GitHub，安装它的包还需要访问 PyPI。

相关：[健康检查的部分](guide:window.settingsHealth#sections)

## 安全检查读取什么 {#health-reads}

安全检查读取的内容比任何智能体都多：Home Assistant 的用户、登录记录、长期访问令牌的记录，以及 YAML 文件。它会向管理员显示写有机密的每一行。智能体只知道机密所在的位置，从不知道机密的值。

只有管理员能看到这些发现，您创建的任何访问密钥都无法读取它们。健康检查智能体在云端 AI 模型上运行时，Phoenix 会对模型隐藏 IP 地址，以及人员、访问密钥、令牌和自动化的名称。文件名和应用名称仍然可见。

相关：[{{label:health.securityEnableLabel}}](guide:window.settingsHealth#security)、[管理员一侧](guide:topic.security#admin)

## 集成共享同一个进程 {#shared-process}

每个集成和每个 Python 包都在 Home Assistant 自己的进程中运行，Phoenix 及其两个包也不例外。它们中的任何一个都能读取 Home Assistant 能读取的内容，包括令牌和 secrets.yaml。

- 只安装您信任的集成，并且只安装您需要的集成。
- 若要对照已知漏洞检查自定义集成所用的包，请在{{label:settings.healthLabel}}中启用 **{{label:health.sectionOutside}}**。如果您希望保持关闭，可以不时启用它运行一次扫描。
