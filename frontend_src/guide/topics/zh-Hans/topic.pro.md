---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "发行版", "Marketplace", "市场", "YAML", "文件", "升级"], "sectionKeywords": { "adds": ["写入文件", "能力", "核心配置", "健康检查修复", "徽章", "调试日志"], "switch": ["安装", "自定义仓库", "卸载", "修复项"], "back": ["降级", "Marketplace 发行版"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro 是 Phoenix MCP 的一个发行版，从它自己的仓库安装，而不是从 Marketplace 安装。它增加了 Marketplace 不允许的工具，例如写入文件，以及更改 YAML 配置和 ESPHome 设备文件。访问密钥、权限、MESA 和审批在两个发行版中的工作方式相同。

## Pro 增加了什么 {#adds}

每个 Pro 工具都需要自己的能力，每项 Pro 能力在每个密钥上都从{{label:caps.modeDeny}}开始。没有角色允许它们，直通模式也不允许。

[{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write)用于自定义卡片、主题和模板等文本文件。[{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)用于你的 YAML 配置，[{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write)用于 ESPHome 设备文件，包括重命名设备。[{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config)用于家的位置、时区和单位。

在 Pro 中，健康检查可以修复需要编辑 YAML 的发现，例如[从 Recorder 中排除写入过多的实体](guide:topic.healthChecks#database)或[移除受信任网络](guide:topic.healthSecurity#repairs)。每项修复都会等待你的批准。

Pro 还会在页面隐藏时让 [Agent Chat 的回复继续进行](guide:window.agentChat#privacy)。Pro 还可以为你允许读取日志的访问密钥[捕获每个集成的调试日志](guide:window.settingsLogs#debug-capture-all)。

指南中的 {{label:guide.proBadge}} 徽章标出只有 Pro 才有的部分。

## 切换到 Pro {#switch}

Pro 会取代 Marketplace 发行版，因此不能同时安装两者。你的访问密钥、设置和历史记录都会保留。

1. 在 Marketplace 中卸载 Phoenix MCP。不要在 **设置** > **设备与服务** 中删除集成。
2. 在 Marketplace 中，把 `https://github.com/leecaochang/Phoenix-MCP-Pro` 添加为自定义仓库，类型选择 **集成**。
3. 安装 Phoenix MCP Pro，然后重启 Home Assistant。

[{{label:settings.about}}](guide:window.settingsGeneral#about)显示正在运行的发行版。

如果你没有先卸载 Phoenix MCP 就安装了 Pro，Home Assistant 会显示一个修复项。Marketplace 仍会列出 Marketplace 发行版，它的下一次更新会取代 Pro。要解决这个修复项，请完成第 1 到 3 步。

## 切换回去 {#back}

在 Marketplace 中卸载 Phoenix MCP Pro，安装 Phoenix MCP，然后重启 Home Assistant。Marketplace 发行版会移除所有 Pro 能力的授权。如果你再次切换到 Pro，它们会是{{label:caps.modeDeny}}。
