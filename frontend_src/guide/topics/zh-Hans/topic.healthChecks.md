---
{"id": "topic.healthChecks", "title": "维护检查", "parent": "workspace.health", "order": 10, "keywords": ["发现类型", "检查"], "sectionKeywords": {"integration-failed": ["设置失败", "未加载", "重新安装", "文件丢失"], "host": ["内存", "处理器", "CPU", "温度", "System Monitor", "交换空间", "磁盘寿命", "eMMC", "NVMe", "压力", "PSI", "UPS", "NUT", "打开的文件", "media", "share"], "backups": ["备份", "自动备份", "网络共享", "Home Assistant Cloud", "快照"], "updates": ["发行说明", "未读取", "外部查询", "OSV", "漏洞", "不兼容变更", "破坏性更新", "补丁版本", "已移除存储库", "HACS"], "broken-references": ["失效的引用", "不存在的实体", "自定义卡片", "群组", "移除缺失的成员"], "control-paths": ["原因", "自动化", "冲突", "相互抵消", "控制路径", "重复"], "ha-repairs": ["国家", "货币", "单位制", "单位系统", "英制"], "tidy-ups": ["整理", "没有区域", "没有实体", "空设备", "设备类别", "未使用的辅助元素", "未使用的脚本", "主题", "语音", "语音助手", "别名", "同名", "重复名称"], "automations": ["自动化", "触发器", "条件", "日落", "日程"], "batteries": ["电池", "虚线", "耗电", "耗尽电量"], "slow-start": ["启动时间", "启动缓慢", "设置时间", "重启"], "database": ["数据库", "记录器", "Recorder", "数据库大小", "存储", "行", "停止记录", "排除"], "offline-devices": ["离线", "不可用", "集线器", "REST", "命令行", "无设备"], "reported-problems": ["问题传感器", "烟雾", "一氧化碳", "燃气", "漏水", "水", "拆动", "卡住", "锁", "警报", "警报器", "扫地机", "割草机", "打开", "关闭"]}}
---
大多数发现都会说明哪里出了问题以及如何修复。本页中的发现需要了解更多背景后再处理。

## {{label:health.sectionUpdates}} {#updates}

扫描时，无论是否设置了决策账户，Phoenix 都会向 Home Assistant 获取最多 20 个待安装更新的发行说明。Home Assistant 可能会从更新的来源（例如 GitHub）下载这些说明。

设置了[决策账户](guide:window.settingsProviders#decision-provider)时，Phoenix 会把发行说明发送给它，并把可能造成破坏的更新列为“{{label:health.severityHigh}}”。如果 Phoenix 无法读取某个更新的发行说明（例如关闭“{{label:health.sectionOutside}}”时的 Home Assistant Core），发现会说明这一点。请在安装更新前自己阅读发行说明。

开启[{{label:health.sectionOutside}}](guide:window.settingsHealth#sections)后，Phoenix 会在 Home Assistant 网站上读取 Home Assistant Core 的发行说明，并列出影响您所用集成的不兼容变更。如果找到任何不兼容变更，该更新列为“{{label:health.severityHigh}}”。您正在运行的版本的补丁版本只包含错误修复，因此 Phoenix 不会为它列出不兼容变更。

开启“{{label:health.sectionOutside}}”后，Phoenix 还会检查自定义集成所用的软件包及其引入的软件包是否有已知漏洞。该发现会指出修复它们的版本。

只有当 Home Assistant 可从家庭外部访问，且攻击者能通过网络利用该漏洞时，漏洞才列为“{{label:health.severityHigh}}”。否则列为“{{label:health.severityMedium}}”，并由该发现说明原因。

如果 Home Assistant Core 落后最新版本 4 个月或以上，其更新列为“{{label:health.severityMedium}}”。落后 6 个月时列为“{{label:health.severityHigh}}”。如果没有更新实体提供 Core 的更新（例如在容器安装中），Phoenix 会按今天的日期计算月数。

如果其中某个软件包是已知的恶意软件，该发现的级别为{{label:health.severityHigh}}，并把恶意软件公告列在最前面。更新该软件包没有用。请按照发现中的步骤处理，最后一步是更改 Home Assistant 保存的密码和令牌。

同样的外部查询还会对照 HACS 已移除存储库列表，检查您手动安装的自定义集成。Marketplace 已经会检查它自己安装的内容。Phoenix 通过每个集成的清单文件（manifest）中的 GitHub 链接找到其存储库。如果清单文件中没有这样的链接，扫描会把该集成列为{{label:health.coverageNotCheckedLabel}}。

## {{label:health.sectionRepairs}} {#ha-repairs}

Phoenix 会列出 Home Assistant 在**设置**中显示的修复项，措辞与之相同。它会略去其他健康检查集成提出的修复项，并自行检查这些问题。如果另一项发现已经涵盖某个修复项（例如自动备份失败），Phoenix 不会再列出该修复项。

要求重启 Home Assistant 的修复项列为“{{label:health.severityLow}}”，等待重启的主机也是如此。一天后两者都列为“{{label:health.severityMedium}}”。如果您在 Home Assistant 中推迟了主机重启，Phoenix 不会报告它。

在 [Phoenix MCP Pro](guide:topic.pro) 中，其中三项带有修复，修复会等待您的审批：

- 未设置国家：**{{label:health.setCountry}}** 会根据您的时区填入国家。
- 货币已停用：**{{label:health.setCurrency}}** 会改用您所在国家的货币。
- `configuration.yaml` 中的英制单位制：**{{label:health.useUsCustomary}}** 会替换它。Home Assistant 已经把英制转换为美国惯用单位，所以您看到的内容不会变化。

只有在有一个明确的值时，Pro 才会修复这些项。如果时区是 UTC 之类，或所在国家有多种货币，请自己更改设置。

## {{label:health.sectionReferences}} {#broken-references}

如果自动化、仪表盘卡片或其他任何东西引用了已不存在的实体，该发现会列出这些不存在的实体。对于仪表盘，它还会显示每个实体所在的位置：视图、部分、卡片以及卡片中的条目。如果 Home Assistant 有移除记录，发现项会显示每个实体的移除时间。

对于每个缺失的实体，[审阅](guide:topic.healthReview)会建议现在起相同作用的实体，或说明无法确定。它在 ID 与旧 ID 有相同词语的同类或相关类型的实体中选择，例如为 `switch.garden_pump` 选出 `switch.garden_pump_zb`。

如果 Phoenix 无法读取健康模型的审阅结果，则改由[决策提供商](guide:window.settingsProviders#decision-provider)选出实体，但仅限最严重的 30 个发现。

如果两者都没有给出答案，该发现只会建议非常接近的实体，也就是保留旧 ID 中每个词、只多出 `zb` 之类的词或数字的实体。如果有多个符合，或一个都不符合，智能体会询问您要使用哪个。

Phoenix 无法确定自定义卡片中的引用是否失效，因为自定义卡片的字段不一定是实体 ID。

在自动化和脚本中，Phoenix 还会报告：

- 已不存在的设备、区域、楼层和标签。
- Home Assistant 中没有的动作，除非其集成未能启动。
- 动作中指定的、已不存在的集成条目，例如重新加载集成的动作。
- 动作不适用或不支持的实体。
- 自动化中没有任何触发器使用的触发器 ID。
- Home Assistant 已按集成拆分为多个设备的设备 ID。这些 ID 目前仍可使用，因此该发现列为“{{label:health.severityLow}}”。
- 等待已拆分设备旧 ID 的事件触发器。它们永远不会触发，因此该发现列为“{{label:health.severityHigh}}”。
- 等待已不存在的用户账户的事件触发器。
- 实体不可能处于的状态，例如开关的 `On`，或选择器中没有的选项。Phoenix 只检查状态集合固定的实体，因此不判断传感器的值。
- 实体没有的属性。只有当实体的历史记录显示至少两种不同状态，且其中都没有该属性时，Phoenix 才会报告。

模板辅助元素和 YAML 中的模板实体也会接受同样的实体、设备、区域、楼层、标签和动作检查。

实体 ID 以模板写成时，只有当模板总是得出同一个 ID（例如 `{{ 'light.' ~ 'porch' }}`）时，Phoenix 才会检查它。Phoenix 不检查依赖状态或变量的模板。

如果状态类别为 `total_increasing` 的模板传感器把缺失的来源算作 0（例如使用 `float(0)`），Phoenix 会报告它。来源恢复后，Home Assistant 会把全部总量再次加到您的能源统计中。请为该传感器设置可用性模板，例如 `{{ has_value('sensor.meter') }}`。

在模板中，Phoenix 还会报告不存在的函数，例如把 `states()` 写成 `state()`。在不是由蓝图创建的自动化中，Phoenix 还会报告没有任何地方设置值的名称，例如没有加引号的 `off`。Phoenix 不会报告你用 `is defined` 检查过或给了 `default` 的名称。

在仪表盘上，Phoenix 会报告：

- 已不存在的设备、区域、楼层、标签和用户账户。
- 指向该仪表盘上已不存在的视图的链接。
- Home Assistant 中没有的动作。
- 未安装的主题。
- 含有大写字母的实体 ID。
- 内置图标集中没有的 `mdi:` 图标。

在自定义卡片中，Phoenix 只检查点击、长按和双击动作。

在自动化、脚本和仪表盘之外，Phoenix 还会报告：

- 使用已移除的语音或对话引擎的语音助手。
- 使用已移除的传感器或预测的能源仪表盘。
- 文件已不存在，或从两个地址加载同一卡片的仪表盘资源。
- 跟踪已移除的设备追踪器的人员。
- 监视已移除的实体或使用已移除的通知动作的警报。
- 发送到已移除的通知动作的通知组。
- 读取已移除实体的 YAML 辅助元素。
- 温度或湿度传感器已被移除的区域。
- 针对已移除实体的 `customize:` 条目。
- 使用了内置图标集中没有的 `mdi:` 图标的实体、区域、楼层、标签和脚本。

请在**设置** > **仪表盘** > **资源**中移除仪表盘资源，或在 Phoenix MCP Pro 中使用 [{{label:health.removeResource}}](#yaml-repairs)。

仪表盘上的发现也可以由智能体修复。它可以把失效的引用改为存在的区域、设备、视图、动作、主题或图标。

它可以把含大写字母的实体 ID 改为小写。它也可以从列表中移除已删除的用户，或移除目标已不存在的主题、图标或链接。它从不删除卡片、视图或分区。

Phoenix 也会检查您在 YAML 中设置的仪表盘。智能体无法更改这些文件，因此发现项会指出需要手动修改的文件。

智能体通过模板辅助元素自身的设置修复它。

对于图标不存在的实体，请选择 **{{label:health.clearIcon}}**。区域、楼层或标签的图标请在 Home Assistant 中它们的设置里更改。

### YAML 修复 {{pro}} {#yaml-repairs}

删除实体后，可用 **{{label:health.removeEntries}}** 清理 `customize:`。**{{label:health.removeMissingMembers}}** 也可以修复仍列出已不存在通知动作的通知组。两者都编辑 `configuration.yaml`，或 `configuration.yaml` 为这些设置包含的那个文件。在你批准之前，两者都不会运行。

如果警报仍列出你已删除的通知动作，请使用 **{{label:health.removeMissingNotifiers}}**。Home Assistant 会在重启后应用此更改。{{label:agentchat.title}} 会提供重启。

如果警报的所有通知动作都已不存在，Phoenix 不会提供 **{{label:health.removeMissingNotifiers}}**。请在 YAML 中编辑该警报，指定新的通知动作。

如果在 YAML 中设置的最小/最大值或群组辅助元素仍列出已删除的实体，请使用 **{{label:health.removeMissingSources}}**。如果辅助元素读取的所有实体都已不存在，请改为选择替代项。

如果警报监视的实体已不存在，请选择 **{{label:health.chooseReplacement}}**。在 YAML 中设置的辅助元素（例如导数或公用事业仪表）读取的实体已不存在时也一样。

从列表中选择一个实体。列表显示同类型的实体，名称最接近的排在前面。然后选择 **{{label:health.replace}}** 并批准更改。智能体不能做这个选择。

Home Assistant 无法重新加载某些辅助元素，例如公用事业仪表。它会在重启后应用更改，{{label:agentchat.title}}会提供重启。

一次替换只处理一个缺失的实体。如果该辅助元素还读取另一个已不存在的实体，请重新运行检查，再选择它的替代项。

**{{label:health.removeMissingMembers}}** 还能修复写在 YAML 中的群组。您批准后，Phoenix 会从该群组中移除不存在的实体，并重新加载群组。Pro 还能修复 `configuration.yaml` 所包含文件中的自动化、脚本或场景里失效的引用。

在 Pro 中，智能体还能修复 YAML `template:` 条目中设置实体状态和属性的模板里的错误或失效引用。该条目必须位于 `configuration.yaml` 中，或位于它为模板包含的那一个文件中。智能体只更改发现项指出位置上的文本。您批准后，Phoenix 会重新加载模板。

如果条目引用的实体、设备、区域、楼层或标签已不存在，请选择 **{{label:health.chooseReplacement}}**，再选择要改用的内容。批准前请检查您的选择：如果条目中的动作使用它，该动作此后会控制您选择的内容。

如果设备触发器、条件或动作引用的设备已不存在，请手动编辑它。它的类型和选项属于旧设备，因此 Phoenix 不提供替代项。

**{{label:health.removeResource}}** 会移除文件已不存在的仪表盘资源。当两个资源加载同一个卡片时，它会移除其中一个，保留由 Marketplace 负责更新的那一个。

## {{label:health.sectionControl}} {#control-paths}

当[审阅](guide:topic.healthReview#automations)发现同一设备上的多个自动化相互抵消，或在同一时间相互重复时，就会出现这个发现。Phoenix 会追查每个自动化控制该设备的途径：直接控制、通过场景或脚本，或者按区域、楼层、标签或设备。

例如，一个自动化在日落时开灯、另一个在日落时关同一盏灯，它们就属于冲突。一个时间开、另一个时间关属于正常。

您自己从仪表盘或用语音运行的场景和脚本也会计入。如果某个自动化在不久后反复抵消它们的效果，例如每隔几分钟或有人移动时，就属于冲突。在固定就寝时间关闭设备的自动化不算。

Phoenix 还会检查过去 10 天的历史记录，找出互相撤销更改的自动化，也就是一个自动化的更改在 10 分钟内被另一个自动化恢复。如果这种情况至少发生 10 次且仍在继续，该发现会列出每次更改由哪个自动化做出、由哪个恢复，以及次数。

如果审阅判断其中一个自动化是有意打断另一个，例如让灯闪烁的警报，该发现会归入“{{label:health.verdictExpected}}”。审阅不会报告普通的搭配，例如感应灯和随后把它关掉的自动化。

在 {{label:health.evidenceDrivers}} 下，这个发现会列出涉及的自动化、场景和脚本。

审阅会说明每一项做什么、何时运行。选择一个名称即可在 Home Assistant 中打开它，并在那里修复问题。

## {{label:health.sectionTemplates}} {#templates}

Phoenix 会读取自动化、脚本和模板辅助元素中的模板，但不会运行它们。它会报告 Home Assistant 接受且不报错的三种错误：

- 把状态当作数字。状态始终是文本，因此把 `states('sensor.temperature')` 与 `20` 比较永远不为真。请先用 `| float(0)` 转换。
- 永远不为真的模板条件。只有模板返回 `true` 时，Home Assistant 才认为模板条件为真。`true` 以外的纯文本、放在引号中的模板，或返回 `on` 的模板始终为假。
- 触发器不能使用的函数。触发器变量和部分触发器字段不能使用 `states()`、`now()` 等函数。在那里使用会导致错误。

对于在 Home Assistant 中编辑的自动化或脚本，选择 **{{label:health.toolAsk}}**，智能体会提出修复方案。

## {{label:health.sectionTidy}} {#tidy-ups}

每个整理类发现都会写明修复它的那一项更改。

如果设备没有区域，Home Assistant 的区域命令、卡片和语音请求就会遗漏它。智能体会把它移到其名称暗示的区域，或询问您要使用哪个区域。

如果设备没有任何实体（连已禁用的实体也没有），它在 Home Assistant 中就不起作用。这通常是移除或重新配对设备后留下的。如果该设备的集成可以移除设备，请选择 **{{label:health.removeOne}}** 并批准请求。

Phoenix 会跳过集线器、带有子设备的设备，以及集成未在运行的设备。如果某个集成条目只有一个设备且没有任何实体，Phoenix 也会跳过该设备。有些集成只提供动作。

如果适用于该设备的护栏不是{{label:rules.modeAllow}}，请改为在 Home Assistant 中移除设备。没有实体的设备无法等待您的审批，因此护栏会拒绝移除。

如果传感器有单位但没有设备类别，Home Assistant 就无法以其他单位显示它的数值。智能体会设置该单位允许的设备类别之一，不更改其他任何内容。

如果您向语音助手公开的实体共用一个名称或别名，使用该名称的语音命令可能会失败。Phoenix 会报告在同一区域内或都没有区域的同名实体。实体的类型无关紧要，因此一盏灯和一个传感器同名也算。

Phoenix 不会报告不同区域的同名实体，因为语音助手会选择与您的语音设备位于同一区域的实体。它也不会报告同一设备的同名传感器，例如电池电量和低电量警告。

只有当您有语音设备，或在过去 30 天内使用过语音助手时，才会运行此检查。

您创建的辅助元素或脚本在同时满足以下所有条件时，算作未使用：

- 创建已超过 30 天
- Home Assistant 中没有任何东西引用它
- 语音助手不能使用它
- 在[{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds)设定的天数内没有变化或运行

如果历史记录比这更短，Phoenix 会查看历史记录所及的全部范围，但至少需要一周的历史记录。

辅助元素的天数是 Phoenix 能回看的范围，所以发现写的是“至少”这么多天。从未运行过的脚本也写“至少”。运行过的脚本则计算距上次运行的天数。

如果脚本或辅助元素已经不存在，但 Home Assistant 仍列出它的实体，Phoenix 会改为报告遗留实体。**{{label:health.removeOne}}** 只删除该实体。

要删除未使用的辅助元素或脚本，请选择 **{{label:health.removeOne}}** 并批准请求。如果 Home Assistant 之外有东西在用它，请改为选择 **{{label:health.ignore}}**。

Phoenix 还会报告这些未使用的项目：

- 没有任何内容设置的自定义集成。
- 没有自动化或脚本使用的蓝图。
- 没有设备或实体的区域。
- 没有区域的楼层。
- 没有任何对象带有的标签。

它会跳过 YAML 文件引用的项目，以及最近两周内创建或更改的项目。对于区域、楼层或标签，它还会跳过仪表盘或集成设置中提到的项目。

区域、楼层或标签只有在用其 ID 指向它时才算被提及。只是用到同一个词的名称或注释不算，例如名为“洗衣完成”的自动化。它还会跳过另一个自定义集成在自身设置过程中安装的集成。

Home Assistant 自带的示例蓝图如果没有被使用，也会被报告，发现会注明它是示例。

要移除未使用的蓝图、区域、楼层或标签，请选择 **{{label:health.removeOne}}** 并批准请求。Phoenix 在删除前会再次确认没有任何东西使用它，并为蓝图保留一份可恢复的副本。

如果未使用的自定义集成是由 Marketplace 或 HACS 安装的，请在那里卸载它。如果是您手动安装的，请从 `custom_components` 中删除它的文件夹。

Phoenix MCP Pro 可以替您删除该文件夹：选择 **{{label:health.removeOne}}** 并批准请求。Phoenix 不会保留该文件夹的副本，因此请确认您可以重新安装该集成，或已有备份。

如果默认主题或默认深色主题已不存在，Home Assistant 会改用自带的主题。您批准后，**{{label:health.useDefaultTheme}}** 会把 Home Assistant 的主题设为默认主题，或清除深色主题设置。

## {{label:health.sectionAutomations}} {#automations}

如果自动化在 [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds) 所设的天数内都没有运行，只有当它的触发器无法解释这一点时才会报告。

如果每个触发器都是正常工作且仍在上报的传感器，自动化只是在等待，Phoenix 不会报告它。很少打开的门上的门磁就是一个例子。

Home Assistant 只有在条件满足时才会把自动化标记为已触发。因此，如果触发器按日程运行（例如日落或固定时间），而条件每次都让自动化停下，这个自动化也是在等待。在日落时检查门是否开着的自动化就是一个例子。

如果某个触发传感器不可用，该触发器就无法触发，发现会指出这个传感器。

如果某个自动化从未运行过，无论它的触发器是什么，Phoenix 都会在它创建超过 30 天后报告它。把 **{{label:health.setAutomationIdle}}** 设为 0 也不会停止这项报告。

如果 Home Assistant 不知道某个自动化是何时创建的，Phoenix 仍会报告它，但发现不写它存在了多久。

Phoenix 会报告过去一周内以错误结束的自动化或脚本。只有之后没有正常完成的运行时，Phoenix 才会计入该错误。已经恢复的自动化或脚本不会被报告。

如果自动化失败是因为它运行的脚本失败，发现会指出该脚本，并链接到脚本自己的发现。请修复脚本，而不是自动化。在其中任一发现上选择 **{{label:health.toolAsk}}**，健康检查智能体都可以为该脚本提出修复。

## 无法启动的集成 {#integration-failed}

Phoenix 会报告启动失败的集成。大多数会提供一个修复，在您批准后重新加载该集成。对于需要您重新登录的集成，发现会请您在 Home Assistant 中重新登录。

如果 Home Assistant 找不到或无法读取集成的文件，重新加载无济于事。在 [Phoenix MCP Pro](guide:topic.pro) 中，**{{label:health.reinstallIntegration}}** 会重新下载已安装的版本，但只适用于由 Marketplace 安装的集成。选择它并批准该修复。随后 {{label:agentchat.title}} 会提出重启，Home Assistant 会在重启时加载重新安装的文件。

## 启动缓慢 {#slow-start}

Home Assistant 启动时，会为每个集成的设置计时。如果某个集成自身的设置用了 20 秒或更久（不计等待其他集成的时间），Phoenix 会报告它。Phoenix 最多报告五个集成，最慢的在前；发现评为{{label:health.severityLow}}，达到 60 秒或更久则为{{label:health.severityMedium}}。

发现会写明用时最长的集成条目。如果是自定义集成，还会写明该集成的版本。如果该集成记录了警告或错误，发现会包含这些日志，以便审阅说明它为什么慢。

## {{label:health.sectionDatabase}} {#database}

如果某个实体每天向 Home Assistant 的数据库写入 1,000 行或更多（按[{{label:health.setDatabaseWindow}}](guide:window.settingsHealth#thresholds)内的日平均值计算），Phoenix 会报告它。

在 Home Assistant 2026.12 或更高版本中，如果某个实体的历史记录占用 50 MB 或更多，且至少占数据库的 5%，Phoenix 还会给出大小方面的发现。大小发现评为{{label:health.severityLow}}，达到 20% 或更多则为{{label:health.severityMedium}}。

要修复这两种发现，请让记录器不再记录该实体。在 [Phoenix MCP Pro](guide:topic.pro) 中，您批准后，**{{label:health.stopRecording}}** 会把该实体加入记录器的排除实体，Home Assistant 重启后便停止记录。

只要文件中有密码或密钥（即使写在注释中），Phoenix MCP Pro 就无法进行这些修复，因为它不会为这样的文件保留恢复副本。此时发现会指出需要删除的那一行。

Phoenix 还会在 Home Assistant 默认的 SQLite 数据库超过 1,000 MB 加上每个实体 2.5 MB 时报告它。该发现会显示记录器保留多少天的历史记录。

在 [Phoenix MCP Pro](guide:topic.pro) 中，您批准后，**{{label:health.shortenHistory}}** 会把它设回 10 天。只有当 YAML 设置的天数超过 Home Assistant 默认的 10 天时才会提供此修复。Home Assistant 重启后，会在第一次每晚清理时删除较早的历史记录。

扫描请求时，Home Assistant 会测量每个实体占用的空间，并将这些大小保留一小时。如果这些大小没能及时得出，该次扫描没有大小方面的发现。这一小时内的下一次扫描会使用它们。

在 MySQL 和 MariaDB 上，大小是近似值。如果数据库无法报告表大小，Phoenix 不会给出大小方面的发现。

## 能源 {#energy}

如果你在使用能源仪表盘，Phoenix 会列出测量能量、但未添加到仪表盘的设备。它会显示每个设备在过去一周测得的电量。一周内没有测得电量的设备不会出现。公用事业仪表和其他对另一个传感器进行累计的传感器不算作单独的设备，因此 Phoenix 也会略过它们。

当发现只列出一个设备时，选择 **{{label:health.addToEnergy}}** 即可把它作为单个设备添加到能源仪表盘。列出多个设备时，请让智能体添加。太阳能或电池的计量表应作为能源来源添加到能源设置中。

Phoenix 还会列出即使在最安静的时段也至少消耗 5 W 的设备。对于每个设备，Phoenix 找出过去七个完整日中每一天最低的小时平均值，并显示其中的中间值。它只使用至少有 20 小时记录的日子，并且需要三天这样的记录。

其中有些设备需要一直开着，例如冰箱或路由器。另一些可能处于待机状态，可以用计划或智能插座关掉。

## 备份 {#backups}

Phoenix 会读取 Home Assistant 的备份设置和备份列表，包括网络共享或云端中的备份。只包含应用的备份不算在内，例如 Home Assistant 更新应用前创建的备份。

如果备份过旧或没有备份，该发现会说明自动备份是尚未设置、已关闭还是已停止运行，以及该怎么做。当最新备份所在的位置无法访问时（例如网络驱动器离线），它也会告诉您。

如果自动备份有存放位置，请选择 **{{label:health.backUpNow}}** 并批准请求。Phoenix 会按您的 Home Assistant 备份设置创建备份。

如果所有备份都留在 Home Assistant 服务器上，另一个“{{label:health.severityLow}}”级发现会建议将它们存放在其他位置。Phoenix 看不到在 Home Assistant 之外生成的备份，例如 NAS 或虚拟机快照。

Home Assistant 会先把每个备份写入自己的磁盘，即使之后会把它复制到别处。如果最新的备份比可用磁盘空间还大，下一次备份就会失败，您会看到一个“{{label:health.severityHigh}}”级发现。

如果自动备份按计划运行，但不包含您的历史记录或任何应用，每种情况都会有一项“{{label:health.severityLow}}”级发现。如果历史记录保存在 Home Assistant 之外的数据库中（例如 MariaDB），Phoenix 不会报告，因为 Home Assistant 无法备份它。

## {{label:health.sectionSystem}} {#host}

Phoenix 会读取 System Monitor 集成过去一周的长期统计。它检查内存使用率、处理器使用率、处理器温度，以及内存、处理器或磁盘拖慢工作的时长。

System Monitor 的内存、处理器、负载、温度和压力传感器默认关闭，请打开它们以启用这些检查。没有这些统计时，Phoenix 会在健康检查期间查看内存是否几乎已满，以及最近五分钟内，内存或磁盘拖慢工作的时间是否至少占 10%。

Phoenix 对每个条件分别统计一周中的小时数。某个条件累计达到至少 24 小时就会报告，处理器过热则为 6 小时：

- 内存几乎已满：使用率达到 90% 或更高，或内存在一小时内至少有 10% 的时间让所有工作停顿。如果 95% 或更高持续 24 小时，该发现的级别为{{label:health.severityHigh}}。
- 处理器繁忙：使用率达到 90% 或更高、15 分钟负载达到核心数的两倍或更高，或处理器有一半时间让工作等待。
- 处理器过热：80 °C 或更高，至少 6 小时。
- 磁盘缓慢：磁盘在一小时内至少有 10% 的时间让所有工作停顿。

内存方面的发现会列出检查期间使用内存最多的应用。处理器繁忙的发现会列出使用处理器最多的应用。

在 Home Assistant OS 上，如果系统磁盘是 eMMC 或 NVMe，Phoenix 还会检查它已用掉多少额定寿命。达到 80% 或更高时，该发现的级别为{{label:health.severityMedium}}；达到 100% 时为{{label:health.severityHigh}}。

System Monitor 监视的其他磁盘（例如 `/media` 或 `/share`）也会检查。使用率达到 90% 或更高时，该发现的级别为{{label:health.severityMedium}}；达到 95% 时为{{label:health.severityHigh}}。

Phoenix 会报告存放配置的磁盘空间不足。可用空间低于 10% 或 5 GB 时，发现的级别为{{label:health.severityMedium}}；低于 5% 或 2 GB 时为{{label:health.severityHigh}}。该发现会说明数据库有多大，以及这块磁盘上的备份占用了多少空间。

如果 System Monitor 中这块磁盘的可用空间传感器已打开，Phoenix 还会检查该传感器最近 30 天的数据。如果按这个速度磁盘会在 60 天内写满，您会看到一个说明何时写满的发现。如果在 14 天内写满，级别为{{label:health.severityMedium}}。

如果通过 NUT 或 APC UPS Daemon 设置的 UPS 正在使用电池供电，或要求更换电池，Phoenix 会报告。

如果 System Monitor 统计某个进程打开的文件数，Phoenix 会报告在一周内持续增长的数量。

## {{label:health.sectionBatteries}} {#batteries}

Phoenix 不会把家用储能电池报告为电量低，因为它每天都会放电。能源仪表盘使用的电池，或带有储存电量传感器的电池，都算作家用储能电池。同时报告储存电量和位置的汽车，电量低时仍会有一项发现。

电池的图表上有一条虚线，把电池的趋势延伸到[{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds)中设置的电量。如果电池开始更快耗电，虚线只按最近一周的读数绘制。

会充电再放电的电池没有虚线。以大幅阶梯方式报告的电池，只有在电量从不上升时才有虚线。

相关：[发现的图表](guide:topic.healthCharts#battery)

## {{label:health.sectionDevices}} {#offline-devices}

当设备的所有实体不可用的时间超过[{{label:health.setOfflineGrace}}](guide:window.settingsHealth#thresholds)时，Phoenix 会报告该设备。带电池的设备报告得较少，因此时限是四倍。

如果集线器离线，它的发现还会列出通过它连接的离线设备。如果某个集成的所有设备都离线，您会看到该集成的一个发现。

离线设备的发现会列出用到它的地方：已开启的自动化、脚本、场景、群组、仪表盘、集成、YAML 文件和 Assist。如果没有任何地方用到这个设备，该发现的级别会降低一级。保障安全的设备（例如烟雾报警器或门锁）会保留原来的级别。

如果 Phoenix 无法读取所有可能用到该设备的地方，发现会说明无法判断，并保留原来的级别。

有些实体不属于任何设备，例如 REST 或命令行传感器。Phoenix 会在这类实体不可用达一周后报告它。它会跳过辅助元素，因为辅助元素读取的实体不可用时，它自己通常也不可用。

按钮、事件、场景和手机在一切正常时也常常不可用，因此 Phoenix 不会将它们报告为离线。

## {{label:health.sectionProblems}} {#reported-problems}

Phoenix 会报告正在检测到烟雾、一氧化碳、燃气、水、拆动、不安全情况或其他问题的传感器。它还会报告卡住的锁、已触发的警报控制面板、仍在鸣响的警报器，以及出错的扫地机或割草机。

有些状态传感器（例如网络存储设备的安全状态）会列出自己的检查项。如果正在报告问题的传感器列出了未通过的检查项，发现会在 **{{label:health.evidenceFailingParts}}** 下显示它们。

如果传感器报告的是不安全情况或其他问题，**{{label:health.sectionTodo}}** 会让您去设备自带的应用或设置中查看，而不是去传感器附近查找。

如果锁、卷帘、阀门、警报控制面板、扫地机或割草机的一次变化超过一小时还没完成，就算作卡住。例如，它可能仍在打开、关闭、上锁、布防或返回底座。

每个发现都会根据 Home Assistant 最多 14 天的历史记录说明该状态持续了多久。Home Assistant 默认保留 10 天。如果该状态或设备的离线时间开始于历史记录之前，发现会写“至少”这么多天。

对于记录器不记录的实体，时间从它最近一次变化算起，而 Home Assistant 重启会重置这个时间。

Phoenix 也会检查护栏隐藏的设备，但智能体看不到它们的发现。

Phoenix 只在您开始扫描时检查这些状态，所以它不是警报系统。要在烟雾或漏水发生时立即得知，请使用自动化或警报。

相关：[{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)
